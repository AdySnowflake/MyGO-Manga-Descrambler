import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

from browser_fetcher import (
    EdgeSession,
    EpisodeLockedError,
    MangaFetchError,
    classify_page_url,
    fetch_episode_with_page,
    fetch_series_episodes,
    find_target_page,
    login_and_save_cookies,
    sanitize_folder_name,
)
from config import get_config
from extract_list import extract_scramble_list
from rename import rename_origin_files
from restore_images import restore_image


def descramble_origin_to_dir(origin_dir: str | Path, target_dir: str | Path) -> int:
    """Descramble all images in `origin_dir` into `target_dir`, then empty the temp folder."""
    origin_path = Path(origin_dir)
    json_path = origin_path / "contentsInfo.json"
    if not json_path.is_file():
        raise FileNotFoundError(f"未找到元数据文件: {json_path}")

    scramble_list = extract_scramble_list(str(json_path))
    if not scramble_list:
        raise ValueError(f"{json_path} 中未解析出有效的 scramble 数据。")

    pad_width = max(2, len(str(len(scramble_list))))
    rename_origin_files(str(origin_path), pad_width=pad_width)

    out_path = Path(target_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for stale_png in out_path.glob("page-*.png"):
        try:
            stale_png.unlink()
        except OSError:
            pass

    restored_count = 0
    for i, scramble in enumerate(scramble_list, start=1):
        image_path = origin_path / f"{i:0{pad_width}d}.jpg"
        if not image_path.is_file():
            print(f"  ⚠️ 缺少第 {i} 页图片，跳过: {image_path.name}")
            continue
        output_file = out_path / f"page-{i:0{pad_width}d}.png"
        restore_image(str(image_path), scramble, str(output_file))
        restored_count += 1

    print(f"🎉 还原完成：{restored_count}/{len(scramble_list)} 页 → {out_path}")

    try:
        shutil.rmtree(origin_path)
        origin_path.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        print(f"⚠️ 清空临时目录 {origin_path} 出错：{exc}")

    return restored_count


def parse_episode_selection(selection: str, episodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Parse user selection: 'free', 'all', or comma-separated indices/ranges like '1-5,8,10-12'."""
    sel = selection.strip().lower()
    if sel in ("free", "f"):
        return [ep for ep in episodes if ep["is_free"]]
    if sel in ("all", "a"):
        return list(episodes)

    chosen_indices: set[int] = set()
    for part in sel.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start_i, end_i = int(start_s.strip()), int(end_s.strip())
            for i in range(min(start_i, end_i), max(start_i, end_i) + 1):
                chosen_indices.add(i)
        else:
            chosen_indices.add(int(part))

    return [ep for ep in episodes if ep["index"] in chosen_indices]


def wait_for_user_page(session: EdgeSession) -> str:
    """Open the start page, then wait until the user reaches a Comic Growl series or episode page."""
    timeout_ms = int(get_config().browser.page_timeout * 1000)
    page = session.get_page()
    try:
        page.goto(get_config().browser.start_url, wait_until="domcontentloaded", timeout=timeout_ms)
    except Exception as exc:
        print(f"⚠️ 起始页没有加载成功（{exc}），请直接在浏览器里打开 Comic Growl。")

    while True:
        answer = input(
            "\n请在浏览器窗口里进入要下载的漫画页面（系列页或某一话），"
            "然后回到终端按【回车键】开始（输入 q 取消）："
        ).strip().lower()
        if answer in ("q", "quit"):
            print("\n⏹️ 已取消。")
            sys.exit(130)

        target = find_target_page(session.context)
        if target is not None:
            kind = "系列页" if classify_page_url(target.url) == "series" else "单话页面"
            print(f"\n🎯 已接管{kind}：{target.url}")
            return target.url
        seen = "、".join(p.url for p in session.context.pages) if session.context else "（无）"
        print(f"  ❌ 当前打开的页面不是 Comic Growl 的系列页或单话页面：{seen}")
        print("     请先在浏览器里进入对应页面，再按回车。")


def run_download_mode() -> None:
    """Open a browser, let the user pick a manga page, then fetch that series or that episode."""
    with EdgeSession() as session:
        target_url = wait_for_user_page(session)
        page = session.get_page()
        if classify_page_url(target_url) == "series":
            run_series_mode(target_url, page)
        else:
            run_single_episode_mode(target_url, page)


def run_series_mode(series_url: str, page: Page) -> None:
    """List the episodes of the series page the user picked and fetch the chosen ones."""
    series_info = fetch_series_episodes(page, series_url, timeout_sec=get_config().browser.page_timeout)
    episodes = series_info["episodes"]
    series_dir_name = series_info["safe_series_title"]

    if not episodes:
        print("❌ 未在系列页面找到任何章节链接。")
        sys.exit(1)

    free_count = sum(1 for ep in episodes if ep["is_free"])
    print(f"\n📖 系列：《{series_info['series_title']}》（共 {len(episodes)} 话，其中标注免费 {free_count} 话）")
    print("-" * 68)
    for ep in episodes:
        print(f"  [{ep['index']:02d}] {ep['title']:<18} | {ep['badge']:<12} | {ep['url']}")
    print("-" * 68)

    print("请选择要抓取的章节：")
    print("  - 输入 free ：仅抓取当前标注免费的话数")
    print("  - 输入 all  ：尝试抓取全部话数（已登录/已购会自动抓取，未解锁自动跳过）")
    print("  - 输入范围  ：例如 1-5 或 1,2,6")
    selection = input("请输入选择（默认 free）：").strip() or "free"

    try:
        targets = parse_episode_selection(selection, episodes)
    except ValueError:
        print(f"❌ 无法解析选择范围：{selection}")
        sys.exit(1)

    if not targets:
        print("⚠️ 没有匹配的章节可抓取。")
        return

    series_root = Path(series_dir_name)
    series_root.mkdir(parents=True, exist_ok=True)

    success_eps = 0
    skipped_eps = 0
    locked_eps = 0
    used_folder_names: set[str] = set()

    for pos, ep in enumerate(targets, start=1):
        ep_folder_name = sanitize_folder_name(ep["title"]) or str(ep["index"])
        if ep_folder_name in used_folder_names:
            ep_folder_name = f"{ep_folder_name}_{ep['index']}"
        used_folder_names.add(ep_folder_name)
        ep_out_dir = series_root / ep_folder_name

        print(f"\n[{pos}/{len(targets)}] 处理第 {ep['index']} 话：{ep['title']} ({ep['badge']})")

        origin_dir = Path(get_config().paths.origin_dir)
        if origin_dir.exists():
            shutil.rmtree(origin_dir)
        origin_dir.mkdir(parents=True, exist_ok=True)

        try:
            result = fetch_episode_with_page(
                page=page,
                episode_url=ep["url"],
                output_dir=str(origin_dir),
                timeout_sec=get_config().browser.page_timeout,
                existing_dir=ep_out_dir,
                skip_if_complete=True,
            )
            if result.get("skipped"):
                skipped_eps += 1
                continue

            missing = result.get("missing_pages", [])
            if missing:
                print(f"  ⚠️ 第 {ep['index']} 话有缺失页：{missing}")

            descramble_origin_to_dir(origin_dir, ep_out_dir)
            success_eps += 1
        except EpisodeLockedError as exc:
            print(f"  🔒 跳过未解锁章节：{exc}")
            locked_eps += 1
        except Exception as exc:
            print(f"  ❌ 抓取失败：{exc}")

    print(
        f"\n✅ 系列处理完成！输出目录：{series_root.resolve()}\n"
        f"   成功：{success_eps} 话 | 已存在且页数一致跳过：{skipped_eps} 话 | 未解锁跳过：{locked_eps} 话"
    )


def run_single_episode_mode(episode_url: str, page: Page) -> None:
    """Fetch the one episode the user picked into a folder they name."""
    origin_dir = Path(get_config().paths.origin_dir)
    if origin_dir.exists():
        shutil.rmtree(origin_dir)
    origin_dir.mkdir(parents=True, exist_ok=True)

    result = fetch_episode_with_page(
        page=page,
        episode_url=episode_url,
        output_dir=str(origin_dir),
        timeout_sec=get_config().browser.page_timeout,
        skip_if_complete=True,
        check_suggested_dir=True,
    )

    if result.get("skipped"):
        return

    suggested = result.get("suggested_title", "")
    if suggested:
        user_input = input(f"请输入输出目录名（直接回车使用 [{suggested}]）：").strip()
        episode_name = user_input or suggested
    else:
        episode_name = input("请输入输出目录名（直接回车使用 restored）：").strip() or "restored"

    target_dir = Path(sanitize_folder_name(episode_name) or "restored")
    descramble_origin_to_dir(origin_dir, target_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MyGO Manga Descrambler - 打开浏览器选好漫画后，全流程抓取并还原 Comic Growl 漫画",
        epilog="其余选项都在 config.toml 中配置。",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="只打开浏览器登录 Comic Growl 并保存 Cookie，不下载",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    try:
        if args.login:
            login_and_save_cookies()
            return
        run_download_mode()
    except (MangaFetchError, RuntimeError) as exc:
        print(f"\n❌ {exc}")
        sys.exit(1)
    except KeyboardInterrupt:
        print(f"\n⏹️ 用户已中断操作。")
        sys.exit(130)


if __name__ == "__main__":
    main()
