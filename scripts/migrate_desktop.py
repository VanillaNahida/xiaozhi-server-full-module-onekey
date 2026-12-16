"""In-place transition from the Windows full-module package to Desktop."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".xz-migrate"
ENV = Path("runtime/conda_env")
PYTHON = ENV / "python.exe"
SERVER = Path("src/main/xiaozhi-server")
MYSQL = Path("runtime/mysql-8.4.7")
DB = Path("data/mysql")
MARK = Path("data/.mysql_init_sucess")
ASSETS = ROOT / "migration-assets"
ARCHIVE = "xiaozhi-ai-launcher-v0.3.0.zip"
URL = "https://cnb.cool/VanillaNahida/xiaozhi-ai-launcher/-/releases/download/v0.3.0/" + ARCHIVE
DIGEST = "192ea4e7d4ab935a65a723507961f3855f80fb2b997b27fd39e944fb099bbccb"
WHEELS = {
    "darkdetect-0.8.0-py3-none-any.whl": "a7509ccf517eaad92b31c214f593dbcf138ea8a43b2935406bbd565e15527a85",
    "psutil-7.2.2-cp37-abi3-win_amd64.whl": "eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988",
    "pyside6_fluent_widgets-1.11.3-py3-none-any.whl": "f2bece3ba45ef1a222d12cff89c4ffc9505644ee25c9db9c1d2175f59231973d",
    "pysidesix_frameless_window-0.8.2-py3-none-any.whl": "512babc82282f893bc5edb5374275f9585785a0c65a20ed00d73c008dedebc5c",
}
COPY = ("runtime", "src", "data", "MySQL密码.txt")
# Dependency trees are rebuilt by the new launcher, skip them entirely.
IGNORE_DIRS = {"node_modules"}
REQUIRED = (
    PYTHON, ENV / "pythonw.exe", MYSQL / "bin/mysqld.exe",
    MYSQL / "my.ini", "runtime/Redis/redis-server.exe", "runtime/Redis/redis.windows.conf",
    "runtime/nodejs-v24.11.0/npm.cmd", "runtime/nodejs-v24.11.0/node.exe",
    "runtime/maven-3.9.11/bin/mvn.cmd", "runtime/jdk-21.0.9/bin/java.exe",
    "runtime/ffmpeg/ffmpeg.exe", "src/main/manager-web/package.json", "src/main/manager-api/pom.xml",
    "src/main/manager-api/src/main/resources/application-dev.yml", SERVER / "app.py",
    SERVER / "requirements.txt",
)


def offline():
    import psutil
    current = psutil.Process()
    skip = {current.pid, current.ppid()}
    for proc in psutil.process_iter(["name", "exe", "cwd"]):
        if proc.pid in skip:
            continue
        name = (proc.info["name"] or "").lower()
        exe, cwd = proc.info["exe"], proc.info["cwd"]
        # Explorer and editors can inherit the package root as cwd. Only its children move.
        database = name in {"mysqld.exe", "redis-server.exe", "xiaozhidesktop.exe"}
        bundled = exe and Path(exe).is_relative_to(ROOT)
        inside = cwd and ROOT in Path(cwd).parents
        server = cwd and Path(cwd) == ROOT and name in {
            "python.exe", "pythonw.exe", "node.exe", "java.exe", "javaw.exe",
        }
        if database or bundled or inside or server:
            raise RuntimeError(f"请先关闭 {name}（PID {proc.pid}）再迁移。")


def linked(path):
    return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def mysql_config(root, new=None):
    """Check the live package, only rewrite the staged copy."""
    db = root / DB
    has_db = db.exists() and any(db.iterdir())
    if has_db or (root / MARK).exists():
        if not all((db / name).is_file() for name in ("mysql.ibd", "ibdata1")):
            raise ValueError("旧数据库不完整，请先检查 data/mysql。")
    ini = MYSQL / "my.ini"
    raw = (root / ini).read_bytes()
    pattern = rb"(?im)^[ \t]*datadir[ \t]*=[ \t]*([^\r\n]*)"
    values = re.findall(pattern, raw)
    if len(values) != 1 or not values[0].strip():
        raise ValueError("my.ini 中 datadir 缺失或重复，请检查配置。")
    value = values[0].decode("utf-8").strip().strip("\"'")
    configured = (root / value).resolve()
    if configured != db:
        # Relocated bundles keep an absolute path ending in data/mysql.
        if Path(*configured.parts[-2:]) != DB:
            raise ValueError(f"自定义 MySQL 数据目录 {configured}，请先核对数据。")
        if configured.exists() and (not configured.is_dir() or any(configured.iterdir())):
            raise ValueError(f"旧目录 {configured} 仍有数据，请先核对并迁移至 {db}。")
        if new is None:
            print(f"MySQL 旧路径已失效，桌面版将使用 {db}")
    if new is None:
        if not has_db:
            print("未发现本地 MySQL 数据，旧密码仅归档。桌面版首次启动需初始化新库。")
        return
    line = f'datadir="{db.as_posix()}"'.encode("utf-8")
    (new / ini).write_bytes(re.sub(pattern, lambda _: line, raw))
    if has_db:
        (new / MARK).touch(exist_ok=True)
    else:
        # Desktop refuses initialization if stale credentials or an empty DB directory exist.
        (new / "MySQL密码.txt").unlink(missing_ok=True)
        if (new / DB).exists():
            (new / DB).rmdir()


def validate():
    if sys.version_info[:2] != (3, 10) or sys.maxsize <= 2**32:
        raise ValueError("需要全模块包自带的 Windows x64 Python 3.10。")
    if ROOT == ROOT.parent or not str(ROOT).isascii() or (ROOT / "app").exists():
        raise ValueError("请使用独立的英文路径，且不能是已安装的桌面版。")
    missing = [str(p) for p in REQUIRED if not (ROOT / p).is_file()]
    if missing:
        raise ValueError("请先补齐旧版全模块一键包（MySQL 8.4.7）。缺少 " + ", ".join(missing))
    for path in ROOT.iterdir():
        if linked(path):
            raise ValueError(f"根目录不支持重定向路径 {path}")
    mysql_config(ROOT)
    if (ROOT / "data/.config_init_success").exists() and not (ROOT / SERVER / "data/.config.yaml").is_file():
        raise ValueError("服务器密钥配置缺失，请检查 data/.config.yaml。")
    offline()


def prepare():
    if WORK.exists():
        raise RuntimeError("存在 .xz-migrate，请确认没有迁移运行并检查上次迁移结果。")
    validate()
    print("小智 AI 全模块一键包 v1.2.0 → 桌面版 v0.3.0")
    print(f"将备份 {ROOT} 下包括隐藏文件在内的全部旧文件到 archive/legacy-*。")
    print("请先关闭服务和其他命令行，迁移期间不要启动服务或关闭此窗口。")
    if input("确认迁移请输入 Y 并回车：").strip().upper() != "Y":
        raise RuntimeError("已取消，旧文件未改动。")

    # The bundled interpreter locks python310.dll and extension modules on Windows.
    # Start the actual migration with a small, independent copy after this process exits.
    WORK.mkdir()
    try:
        worker = WORK / "worker"
        env = ROOT / ENV
        worker.mkdir()
        for file in [env / "python.exe", *env.glob("*.dll")]:
            shutil.copy2(file, worker)
        shutil.copytree(env / "DLLs", worker / "DLLs")
        shutil.copytree(env / "Lib", worker / "Lib",
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests"))
        psutil = Path("Lib/site-packages/psutil")
        shutil.copytree(env / psutil, worker / psutil)
    except BaseException:
        shutil.rmtree(WORK, ignore_errors=True)
        raise


def checked(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"{path.name} 校验失败，请重新下载官方迁移附件。")
    return path


def unpack(stage):
    # The temporary Python lacks Conda's OpenSSL DLLs. Windows curl uses Schannel.
    curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    if not curl.is_file():
        raise RuntimeError("未找到 Windows 自带的 curl.exe，请先安装或修复系统 curl。")
    archive = stage / ARCHIVE
    print("从 CNB 下载桌面启动器…")
    result = subprocess.run([
        str(curl), "-q", "--fail", "--location", "--proto", "=https",
        "--proto-redir", "=https", "--connect-timeout", "20", "--max-time", "600",
        "--retry", "2", "--max-filesize", str(32 * 1024**2), "--progress-bar",
        "--output", str(archive), URL,
    ])
    if result.returncode:
        raise RuntimeError(f"CNB 下载失败（curl {result.returncode}），请检查网络后重试。")
    with zipfile.ZipFile(checked(archive, DIGEST)) as package:
        package.extractall(stage)
    new = stage / ARCHIVE.removesuffix(".zip")
    for name in (".gitignore", ".gitattributes"):
        (new / name).unlink()
    for name in (".github", "tests", "packaging"):
        shutil.rmtree(new / name)
    new.rename(stage / "new")
    return stage / "new"


def inventory(root=ROOT):
    """Reject redirected data and keep a size/mtime snapshot for the final offline check."""
    files = {}

    def scan(folder):
        with os.scandir(folder) as items:
            for entry in items:
                item = Path(entry.path)
                relative = item.relative_to(root)
                # Dependency directories hold npm's self-reference links and are not migrated.
                if entry.is_dir(follow_symlinks=False) and entry.name in IGNORE_DIRS:
                    continue
                info = entry.stat(follow_symlinks=False)
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError(f"不支持链接或重定向目录 {relative}")
                if entry.is_dir(follow_symlinks=False):
                    scan(item)
                else:
                    files[relative] = (info.st_size, info.st_mtime_ns)

    for name in COPY:
        path = root / name
        if path.is_file():
            info = path.stat()
            files[Path(name)] = (info.st_size, info.st_mtime_ns)
        elif path.is_dir():
            scan(path)
    return files


def copy_package(new):
    files = inventory()
    size = sum(length for length, _ in files.values())
    needed = size + 2 * 1024**3
    if shutil.disk_usage(ROOT).free < needed:
        raise OSError(f"剩余空间不足，至少需要 {needed / 1024**3:.1f} GiB。")
    print(f"复制运行环境、服务源码及数据，共 {size / 1024**3:.2f} GiB。")
    robocopy = Path(os.environ["SystemRoot"]) / "System32/robocopy.exe"
    for name in COPY:
        source = ROOT / name
        if source.is_dir():
            print(f"正在复制 {name}…")
            result = subprocess.run([str(robocopy), str(source), str(new / name),
                                     "/E", "/XJ", *("/XD", *IGNORE_DIRS),
                                     "/MT:8", "/R:1", "/W:1",
                                     "/NFL", "/NDL", "/NJH", "/NP"])
            if result.returncode not in (0, 1):
                raise OSError(f"复制 {name} 失败，Robocopy 返回 {result.returncode}")
        elif source.is_file():
            shutil.copy2(source, new / name)
    if inventory(new) != files:
        raise OSError("副本与源文件大小或修改时间不一致。")
    (new / "data").mkdir(exist_ok=True)
    (new / "data/.desktop_welcome").touch()
    mysql_config(ROOT, new)
    return files


def python(root, *args):
    env = dict(os.environ, PIP_CONFIG_FILE=os.devnull)
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        env.pop(key, None)
    env["PATH"] = os.pathsep.join([str(root / ENV / sub) for sub in (".", "Library/bin", "Scripts")]
                                 + [env["PATH"]])
    subprocess.run([str(root / PYTHON), "-I", "-B", "-X", "utf8", *args],
                   cwd=root, env=env, check=True)


def install(new):
    pip = ("-m", "pip", "--isolated", "--disable-pip-version-check")
    # The server and GUI share Python. Keep Torch, Opus, Qt and server connectors.
    requirements = new / SERVER / "requirements.txt"
    data = requirements.read_bytes()
    # Desktop pins psutil during all subsequent server dependency updates.
    requirements.write_bytes(re.sub(rb"(?im)^psutil==7\.1\.3(?=\r?$)", b"psutil==7.2.2", data))
    tools = new / "scripts/requirements.txt"
    tools.write_bytes(re.sub(rb"(?im)^PyAudio\r?\n", b"", tools.read_bytes()))
    if not any(re.search(rb"(?im)^\s*pyaudio\b", p.read_bytes())
               for p in (new / "src/main").glob("*/requirements.txt")):
        python(new, *pip, "uninstall", "-y", "PyAudio")
    deps = ["-r", "requirements.txt", "mysql-connector-python", "ruamel.yaml", "requests"]
    if all((ASSETS / name).is_file() for name in WHEELS):
        deps.extend(str(checked(ASSETS / name, digest)) for name, digest in WHEELS.items())
        try:
            python(new, *pip, "install", "--no-index", *deps)
            return
        except subprocess.CalledProcessError:
            print("运行环境缺少其他依赖，尝试联网补齐。")
    python(new, *pip, "install", "--only-binary=:all:", *deps)


def smoke(root):
    python(root, "-c", """
import sys, os
sys.path.insert(0, os.getcwd())
import psutil, mysql.connector, ruamel.yaml, requests
import torch, opuslib_next
# Qt 组件在部分旧运行环境里无法加载，界面检查失败不中止迁移。
try:
    import qfluentwidgets, qframelesswindow
except ImportError as exc:
    print(f"警告：Qt 组件导入失败（{exc}），跳过界面检查，迁移继续。")
else:
    from app.ui.window import Window
    from app.services.commands import services
    from pathlib import Path
    missing = [str(p) for cmd in services(Path.cwd()).values() for p in cmd.missing()]
    if missing:
        raise FileNotFoundError(', '.join(missing))
""")


def move(source, target):
    for attempt in range(20):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.25)


def switch(root, work, new):
    backups = root / "archive"
    backups.mkdir(exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=time.strftime("legacy-%Y%m%d-%H%M%S-"), dir=backups))
    print(f"旧版备份目录 {backup}")
    original = [p for p in root.iterdir() if p not in (work, backups, root / "backup")]
    incoming = list(new.iterdir())
    try:
        for path in original:
            move(path, backup / path.name)
        for path in incoming:
            move(path, root / path.name)
        smoke(root)
    except BaseException:
        print("切换失败，正在还原旧版…")
        # An interruption may occur immediately after a rename.
        errors = []
        for path in reversed(incoming):
            if not path.exists():
                try:
                    move(root / path.name, path)
                except OSError as exc:
                    errors.append(str(exc))
        for path in reversed(original):
            old = backup / path.name
            if old.exists():
                try:
                    move(old, path)
                except OSError as exc:
                    errors.append(str(exc))
        if errors:
            raise RuntimeError(f"未能完整回滚！请保留 {backup} 和 {work}。\n" + "\n".join(errors))
        shutil.rmtree(new, ignore_errors=True)
        print("旧版已还原。")
        raise
    return backup


def migrate():
    if Path(sys.executable).resolve() != WORK / "worker/python.exe":
        raise RuntimeError("请通过迁移 BAT 启动。")
    validate()
    stage = WORK / "stage"
    stage.mkdir()
    try:
        print("[1/4] 获取并校验桌面版 v0.3.0…")
        new = unpack(stage)
        print("[2/4] 准备旧版副本…")
        files = copy_package(new)
        print("[3/4] 清理旧启动器依赖并安装桌面依赖…")
        install(new)
        smoke(new)
        validate()
        if inventory() != files:
            raise RuntimeError("迁移期间旧文件发生变化，请关闭服务后重试。")
        offline()
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    print("[4/4] 备份原文件并切换桌面端…")
    try:
        switch(ROOT, WORK, new)
    except BaseException:
        if not new.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    shutil.rmtree(stage, ignore_errors=True)
    print("迁移完成。今后请双击 XiaozhiDesktop.exe 启动。")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(line_buffering=True)
        {"prepare": prepare, "migrate": migrate}[sys.argv[1]]()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit(f"迁移中止 · {exc or '用户取消'}")
