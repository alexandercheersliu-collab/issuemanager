from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image
from streamlit.testing.v1 import AppTest


def _run_sidebar() -> AppTest:
    return AppTest.from_string(
        "import streamlit as st\n"
        "import app\n"
        "st.session_state['rendered_page'] = app._render_sidebar("
        "{'id': 1, 'username': 'demo', 'role': 'student'})\n",
        default_timeout=15,
    ).run()


def test_sidebar_uses_icon_only_brand_and_material_navigation():
    at = _run_sidebar()

    assert not at.exception
    markdown = "\n".join(element.value for element in at.markdown)
    assert "智能错题本" not in markdown
    assert "AI 学习助手" not in markdown
    images = [
        image
        for element in at.get("image")
        for image in element.proto.imgs
    ]
    assert any(image.alt == "智能错题本图标" for image in images)
    notebook = next(
        (button for button in at.button if button.key == "nav_notebook"), None
    )
    assert notebook is not None
    assert notebook.icon == ":material/menu_book:"


def test_sidebar_icon_loads_from_outside_project_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    at = _run_sidebar()

    assert not at.exception
    images = [image for element in at.get("image") for image in element.proto.imgs]
    assert any(image.alt == "智能错题本图标" for image in images)


def test_packaged_launcher_serves_login_icon_outside_project_directory(tmp_path):
    root = Path(__file__).resolve().parents[1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    server = textwrap.dedent(
        f"""
        from types import SimpleNamespace
        from streamlit import config as st_config
        from streamlit.web import bootstrap as st_bootstrap
        from deploy import launcher

        launcher.needs_config = lambda: False
        launcher.start_api_server = lambda: SimpleNamespace(should_exit=False)
        launcher.webbrowser.open = lambda url: None
        real_run = st_bootstrap.run

        def run(app_py, is_hello, args, flags):
            flags["server.port"] = {port}
            st_config.set_option("server.port", {port})
            return real_run(app_py, is_hello, args, flags)

        st_bootstrap.run = run
        launcher.main()
        """
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root)
    process = subprocess.Popen(
        [sys.executable, "-c", server],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(process.stdout.read())
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/_stcore/health", timeout=0.2
                ) as response:
                    if response.status == 200:
                        break
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        else:
            raise RuntimeError("Streamlit did not become healthy")

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/app/static/icon.png", timeout=2
        ) as response:
            assert response.headers.get_content_type() == "image/png"
            assert response.read() == (root / "static" / "icon.png").read_bytes()
    finally:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


def test_sidebar_user_card_omits_initials():
    at = _run_sidebar()

    assert not at.exception
    markdown = "\n".join(element.value for element in at.markdown)
    assert "user-avatar" not in markdown
    assert "demo" in markdown
    assert "学生" in markdown


def test_sidebar_account_area_omits_standalone_version():
    at = _run_sidebar()

    assert not at.exception
    assert not at.get("caption")


def test_sidebar_button_navigation_updates_current_page():
    at = _run_sidebar()

    assert not at.exception
    notebook = next(
        (button for button in at.button if button.key == "nav_notebook"), None
    )
    assert notebook is not None
    notebook.click().run()

    assert not at.exception
    assert at.session_state["rendered_page"] == "notebook"


def test_pwa_manifest_uses_chinese_brand_and_existing_icons():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "static" / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["name"] == "智能错题本"
    assert manifest["short_name"] == "智能错题本"
    manifest_url = "http://localhost:8501/app/static/manifest.json"
    for icon in manifest["icons"]:
        path = root / "static" / Path(icon["src"]).name
        assert urllib.parse.urljoin(manifest_url, icon["src"]) == (
            f"http://localhost:8501/app/static/{path.name}"
        )
        with Image.open(path) as image:
            expected = tuple(int(value) for value in icon["sizes"].split("x"))
            assert image.size == expected


def test_mobile_pwa_manifest_supports_phone_and_tablet_home_screen():
    mobile = Path(__file__).resolve().parents[1] / "mobile"
    manifest = json.loads((mobile / "public" / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["id"] == "./"
    assert manifest["start_url"] == "./"
    assert manifest["scope"] == "./"
    assert manifest["display"] == "standalone"
    assert manifest["orientation"] == "any"
    icons = {icon["sizes"]: icon for icon in manifest["icons"]}
    for size in ("192x192", "512x512"):
        icon = icons[size]
        assert icon["type"] == "image/png"
        path = mobile / "public" / Path(icon["src"])
        with Image.open(path) as image:
            assert image.size == tuple(int(value) for value in size.split("x"))


def test_mobile_html_supports_ios_home_screen_launch():
    mobile = Path(__file__).resolve().parents[1] / "mobile"
    html = (mobile / "index.html").read_text(encoding="utf-8")

    assert '<meta name="mobile-web-app-capable" content="yes" />' in html
    assert '<meta name="apple-mobile-web-app-capable" content="yes" />' in html
    assert '<meta name="apple-mobile-web-app-title" content="智能错题本" />' in html
    assert '<link rel="apple-touch-icon" href="./icons/apple-touch-icon.png" />' in html
    assert '<link rel="icon" href="./icons/icon-192.png" />' in html
    with Image.open(mobile / "public" / "icons" / "apple-touch-icon.png") as image:
        assert image.size == (180, 180)
