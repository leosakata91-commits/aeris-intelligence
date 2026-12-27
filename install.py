"""Install ShopFlow into a fresh local Voyager workspace."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

from demo import export

HERE = Path(__file__).resolve().parent
SNAPSHOT = "b13f717c2d7859f6d24d4ed41afee6bac11729a917a772ca4727cd5e5ffe1a00"
OLD = "d1f61f428c36bf352f117d0311ef0cd7cfd17e3c2199842268490ec04875b862"
EXPECTED = "d021822650e72e1333cd3f62b282998929575acb7155ede2c7e02c740ece72d9"


def replace(path, old, new, *, multiple=False):
    text = path.read_text(encoding="utf-8")
    if old not in text or (not multiple and text.count(old) != 1):
        raise ValueError("Unexpected source layout in " + path.name)
    path.write_text(text.replace(old, new), encoding="utf-8")


def dependencies(root):
    meta = json.loads(
        (root / "vendor/shared-packages.json").read_text(encoding="utf-8")
    )
    for entry in meta["packages"].values():
        path = root / "vendor/wheels" / entry["wheel"]
        if sha256(path.read_bytes()).hexdigest() != entry["wheelSha256"]:
            raise ValueError("Mismatched dependency: " + path.name)
        with ZipFile(path) as wheel:
            files = {
                file: sha256(wheel.read(file)).hexdigest() for file in wheel.namelist()
            }
        if files != {f["path"]: f["sha256"] for f in entry["wheelFiles"]}:
            raise ValueError("Unexpected wheel contents")
    wheel = root / "vendor/wheels/commerce_service-0.1.0-py3-none-any.whl"
    if sha256(wheel.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError("Unsupported commerce wheel")
    replace(root / "uv.lock", OLD, EXPECTED)
    replace(
        root / "frontend/package-lock.json",
        "registry.anpm.alibaba-inc.com",
        "registry.npmjs.org",
        multiple=True,
    )


def configure_demo(root):
    """Customize the bundled demo seed only. Never touch a running store or database."""
    seed = root / "backend/voyager/seed.py"
    prefix = "'id':'merchant-main','name':'"
    original = seed.read_text(encoding="utf-8").split(prefix, 1)[1].split("'", 1)[0]
    if not original or len(original) > 32:
        raise ValueError("Unexpected merchant identity")
    merchant = "leo"
    replace(seed, prefix + original + "'", prefix + merchant + "'")
    replace(seed, original + "的", merchant + "的", multiple=True)
    replace(root / "frontend/src/App.tsx", f'|| "{original}";', f'|| "{merchant}";')
    replace(
        root / "backend/voyager/domain/opportunity_seed.py",
        f"投影到{original}的商家商品",
        "投影到当前商家的商品",
    )
    knowledge = root / "data/merchant-knowledge"
    replace(
        knowledge / "evaluation-cases.json", original + "的店铺", merchant + "的店铺"
    )
    replace(
        knowledge / "manifest.json", f'"{original}"', f'"{merchant}"', multiple=True
    )
    replace(
        root / "README.md",
        f'"{original}"是当前工作空间的商家名称',
        f"示例商家为 {merchant}",
    )
    # Keep shop-specific prompts aligned with the fixture, without changing test logic.
    for name in ("test_answer_operational_validation.py", "test_merchant_intent.py"):
        path = root / "backend/tests" / name
        replace(path, original + "的", merchant + "的", multiple=True)


def integrate(root):
    app = root / "backend/voyager"
    tools = app / "application/domain_runtime.py"
    skills = app / "application/agent_skills.py"
    replace(
        app / "application/r5_branch_evidence.py",
        "DOMAIN_READS | {'search_knowledge'}",
        "DOMAIN_READS | {'search_knowledge','scan_fulfillment'}",
    )
    pkg = root / "backend/shopflow"
    pkg.mkdir()
    for name in ("__init__.py", "engine.py", "native.py"):
        shutil.copyfile(HERE / "shopflow" / name, pkg / name)
    folder = root / "skills/shopflow-triage"
    folder.mkdir()
    shutil.copyfile(HERE / "shopflow/SKILL.md", folder / "SKILL.md")
    replace(
        skills,
        "BUILTIN_BOOTSTRAP_MARKER =",
        'ALLOWED_TOOLS.add("scan_fulfillment")\nREAD_ONLY_TOOLS.add("scan_fulfillment")\nBUILTIN_BOOTSTRAP_MARKER =',
    )
    replace(
        tools,
        "def catalog():",
        "from shopflow.native import attach, descriptor\n\ndef catalog():",
    )
    replace(
        tools, "if name not in RETIRED]", "if name not in RETIRED] + [descriptor()]"
    )
    replace(
        tools,
        "    return Toolkit(tools=result)",
        "    attach(result, runtime, control, branch_id, allow)\n    return Toolkit(tools=result)",
    )
    marker = "    @app.get('/api/workspace')"
    replace(
        app / "server.py",
        marker,
        """    from shopflow.native import report, Options

    @app.get("/api/shopflow/triage")
    def triage(scope: str = "all", hours: int = 12,
               percent: int = 100, limit: int = Query(10, ge=1, le=30), ident=Depends(identity)):
        if hours not in (6,12,24,48) or percent not in (100,50,10):
            raise DomainError("WINDOW", "不支持的时间范围", 422)
        return report(service, *ident, scope, Options(hours=hours,limit=limit,percent=percent))

"""
        + marker,
    )
    src = root / "frontend/src"
    for name in ("Dispatch.tsx", "dispatch.css"):
        shutil.copyfile(HERE / "shopflow" / name, src / name)
    replace(
        src / "App.tsx",
        "function Workbench()",
        'import Dispatch from "./Dispatch";\nfunction Workbench()',
    )
    anchor = '<section className="console-overview panel">'
    replace(src / "App.tsx", anchor, "<Dispatch />" + anchor)
    for path in [src / "App.tsx", root / "frontend/index.html"]:
        replace(path, "全球卖", "商序", multiple=True)
        replace(path, "Voyager", "ShopFlow", multiple=True)


def build(archive, destination):
    raw = archive.read_bytes()
    if sha256(raw).hexdigest() != SNAPSHOT:
        raise ValueError(
            "Unknown archive. No files changed. Check the supported SHA-256."
        )
    if destination.exists():
        raise FileExistsError(
            "Target exists. Run the existing workspace or choose a new --out directory."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        with ZipFile(BytesIO(raw)) as z:
            z.extractall(tmp)
        root = Path(tmp) / "voyager-agent-main"
        dependencies(root)
        integrate(root)
        configure_demo(root)
        for name in (
            "verify_host.py",
            "check.sh",
            "check.cmd",
            "start.cmd",
            "START_HERE.md",
        ):
            src = HERE / "tools" / name
            if name.endswith(".cmd"):
                (root / name).write_text(
                    src.read_text(encoding="utf-8"), encoding="utf-8", newline="\r\n"
                )
            else:
                shutil.copyfile(src, root / name)
        export(root / "ShopFlow.html")
        readme = root / "README.md"
        readme.write_text(
            "# 商序 ShopFlow · 多平台商家经营 Agent\n\n"
            "首次运行请阅读 [启动与演示](START_HERE.md)。以下为 Voyager 环境与接口参考。\n\n"
            + readme.read_text(encoding="utf-8").replace(
                "# 全球卖 Voyager", "## Voyager 运行环境", 1
            ),
            encoding="utf-8",
        )
        root.rename(destination)
    print("ShopFlow workspace:", destination)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--out", type=Path, default=HERE / ".local" / "shopflow")
    args = cli.parse_args()
    build(args.archive, args.out.resolve())
