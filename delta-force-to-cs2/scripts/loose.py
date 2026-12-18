"""仅供学习参考。封装已筛选的 Source 2 松散目录，逐文件核验 ZIP。Python 3.11+。"""
import argparse
import hashlib
import ntpath
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import zipfile


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return digest(stream)


def check_name(name, seen):
    parts = name.split("/")
    if not name or "\\" in name or ":" in name or parts[0].lower() == "csgo":
        raise ValueError(f"应只有一层 csgo/，请检查资源相对路径 {name!r}")
    for part in parts:
        if part in ("", ".", "..") or part.endswith((" ", ".")) or part.startswith("."):
            raise ValueError(f"非资源路径 {name!r}")
        reserved = ntpath.isreserved(part) if hasattr(ntpath, "isreserved") else PureWindowsPath(part).is_reserved()
        if reserved:
            raise ValueError(f"Windows 保留文件名 {name!r}")
    folded = name.casefold()
    if folded in seen:
        raise ValueError(f"路径重复或大小写冲突 {name!r}")
    seen.add(folded)


def tree_hashes(root):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请输入包含 animation、materials 等资源子目录的暂存目录")
    result = {}
    seen = set()
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError(f"请移除暂存目录中的路径重定向 {path.name}")
        if path.is_file():
            name = path.relative_to(root).as_posix()
            check_name(name, seen)
            result[name] = file_hash(path)
    if not result:
        raise ValueError("暂存目录为空")
    return result


def zip_hashes(path):
    result = {}
    seen = set()
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            if not entry.filename.startswith("csgo/"):
                raise ValueError(f"缺少 csgo/ 前缀 {entry.filename!r}")
            if entry.flag_bits & 1:
                raise ValueError("仅支持可直接读取的 ZIP")
            name = entry.filename.removeprefix("csgo/")
            check_name(name, seen)
            with archive.open(entry) as stream:
                result[name] = digest(stream)
    if not result:
        raise ValueError("ZIP 中没有资源文件")
    return result


def compare(expected, actual, *, allow_extra=False):
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = {n for n in expected.keys() & actual.keys() if expected[n] != actual[n]}
    if missing or changed or (extra and not allow_extra):
        errors = missing | changed
        if not allow_extra:
            errors |= extra
        raise ValueError(
            f"缺失 {len(missing)}，不同 {len(changed)}，额外 {len(extra)}。"
            f"前五项 {sorted(errors)[:5]}"
        )
    return len(extra)


def pack(root, output):
    root = root.resolve(strict=True)
    if output.resolve().is_relative_to(root):
        raise ValueError("输出 ZIP 应放在暂存目录外")
    if output.exists():
        raise FileExistsError(f"输出已存在，请选用其他文件名 {output.name}")
    manifest = tree_hashes(root)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        candidate = Path(temp) / "candidate.zip"
        with zipfile.ZipFile(candidate, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in manifest:
                archive.write(root / name, "csgo/" + name)
        compare(manifest, zip_hashes(candidate))
        # 只发布已回读的文件。若另一个任务抢先写入同名目标，则保留它。
        if os.name == "nt":
            candidate.rename(output)
        else:
            os.link(candidate, output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("pack", help="从已筛选的资源根目录生成 ZIP，拒绝覆盖")
    create.add_argument("folder", type=Path)
    create.add_argument("archive", type=Path)
    verify = commands.add_parser("verify", help="完整读回 ZIP，可比较原目录与另一份全量 ZIP")
    verify.add_argument("archive", type=Path)
    verify.add_argument("--folder", type=Path, help="要求与该目录逐文件相同")
    verify.add_argument("--superset", type=Path, help="要求另一 ZIP 包含全部相同文件")
    args = parser.parse_args()
    if args.command == "pack":
        files = pack(args.folder, args.archive)
    else:
        files = zip_hashes(args.archive)
        if args.folder:
            compare(tree_hashes(args.folder), files)
            print("原目录与 ZIP 逐项一致")
        if args.superset:
            extra = compare(files, zip_hashes(args.superset), allow_extra=True)
            print(f"全量包覆盖全部同名文件，额外 {extra} 项")
    print(f"通过，共 {len(files)} 项。ZIP SHA-256 {file_hash(args.archive)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError) as error:
        sys.exit(f"校验失败。{error}")
