"""FingerprintManager 单元测试。"""

from src.core.fingerprint import FingerprintManager


class TestFingerprintManager:
    def test_default_profile_is_native(self):
        fm = FingerprintManager()
        assert fm.profile_name == "native"

    def test_explicit_profile(self):
        fm = FingerprintManager("default")
        assert fm.profile_name == "default"

    def test_unknown_profile_falls_back_to_native(self):
        fm = FingerprintManager("nonexistent")
        assert fm.config["name"] == "节点原生 Chrome"

    def test_get_init_js_default(self):
        fm = FingerprintManager("default")
        js = fm.get_init_js()
        assert "modifyClickEvent" in js

    def test_get_init_js_stealth(self):
        fm = FingerprintManager("stealth")
        js = fm.get_init_js()
        assert "modifyClickEvent" in js
        # JS 指纹伪装已移除（webdriver/userAgentData 等在 C++/Blink 层实现），
        # stealth 与 default 一样仅保留点击随机化
        assert "webdriver" not in js

    def test_get_browser_args_default(self):
        fm = FingerprintManager("default")
        assert "--disable-background-networking" in fm.get_browser_args()

    def test_get_browser_args_paranoid_alias(self):
        fm = FingerprintManager("paranoid")
        assert "--disable-webgl" not in fm.get_browser_args()

    def test_list_profiles(self):
        profiles = FingerprintManager.list_profiles()
        assert profiles == ["native"]

    def test_register_custom_profile(self):
        FingerprintManager.register_profile(
            "custom",
            {
                "name": "自定义",
                "js_scripts": ["/* custom */"],
                "disable_webgl": True,
            },
        )
        fm = FingerprintManager("custom")
        assert fm.profile_name == "custom"
        assert fm.get_init_js() == "/* custom */"
        assert "--disable-webgl" in fm.get_browser_args()

    def test_config_property(self):
        fm = FingerprintManager("stealth")
        config = fm.config
        assert config["name"] == "节点原生 Chrome"
