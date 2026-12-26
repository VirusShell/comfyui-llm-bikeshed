"""Tests for OAI-compat model resolution (Textgen parallel fetch)."""

from __future__ import annotations

from unittest.mock import patch

import model_list


@patch("config.get_textgen_auth_keys")
@patch("config.get_api_key")
@patch.object(model_list, "_fetch_textgen_loaded_model_from_info")
@patch.object(model_list, "_fetch_models_text_gen_internal")
@patch.object(model_list, "detect_backend")
def test_sync_resolve_textgen_calls_loaded_once(
    mock_detect,
    mock_internal,
    mock_loaded,
    mock_get_api,
    mock_tg_keys,
) -> None:
    mock_detect.return_value = "text_gen_webui"
    mock_internal.return_value = ["alpha"]
    mock_loaded.return_value = "loaded-x"
    mock_get_api.return_value = None
    mock_tg_keys.return_value = ("k", "admin")

    models, backend, loaded = model_list._sync_resolve_oai_compat_models(
        "http://127.0.0.1:5000",
    )
    assert models == ["alpha"]
    assert backend == "text_gen_webui"
    assert loaded == "loaded-x"
    assert mock_loaded.call_count == 1


class TestLoadedModelParsing:
    def test_oai_body_loaded_status(self) -> None:
        data = {
            "data": [
                {"id": "a.gguf", "status": {"value": "unloaded"}},
                {"id": "b.gguf", "status": {"value": "loaded"}},
            ],
        }
        assert model_list._loaded_model_ids_from_oai_models_body(data) == ["b.gguf"]

    def test_lm_studio_rest_loaded_key(self) -> None:
        body = {
            "models": [
                {"key": "idle", "loaded_instances": []},
                {"key": "active", "loaded_instances": [{"id": "inst-1"}]},
            ],
        }
        assert model_list._loaded_model_from_lm_studio_rest(body) == "active"

    @patch.object(model_list, "_fetch_models_oai_compat", return_value=["m1"])
    @patch.object(model_list, "_fetch_loaded_model_from_oai_models", return_value="m1")
    @patch.object(model_list, "detect_backend", return_value="llamacpp")
    @patch("config.get_api_key", return_value=None)
    @patch("config.get_textgen_auth_keys", return_value=(None, None))
    def test_llamacpp_returns_loaded_model(
        self,
        _tg,
        _api,
        _det,
        mock_loaded,
        _models,
    ) -> None:
        models, backend, loaded = model_list._sync_resolve_oai_compat_models(
            "http://127.0.0.1:8080",
        )
        assert backend == "llamacpp"
        assert loaded == "m1"
        mock_loaded.assert_called_once()


@patch("config.auth.get_api_key", return_value=None)
@patch("config.auth.get_textgen_auth_keys", return_value=("k", "admin"))
class TestSyncResolveLoadedModel:
    def test_openai_has_no_loaded_model(self, _tg, _api) -> None:
        with patch.object(model_list, "_fetch_loaded_model_from_oai_models") as m:
            assert model_list.sync_resolve_loaded_model("http://h", "openai") is None
        m.assert_not_called()

    def test_lm_studio_uses_rest_loaded_instances(self, _tg, _api) -> None:
        with patch.object(
            model_list, "_fetch_lm_studio_loaded_model", return_value="active",
        ) as m:
            loaded = model_list.sync_resolve_loaded_model("http://h", "lm_studio")
        assert loaded == "active"
        m.assert_called_once_with("http://h", api_key=None)

    def test_textgen_uses_model_info_with_api_key(self, _tg, _api) -> None:
        with patch.object(
            model_list, "_fetch_textgen_loaded_model_from_info", return_value="ckpt",
        ) as m:
            assert (
                model_list.sync_resolve_loaded_model("http://h", "text_gen_webui")
                == "ckpt"
            )
        m.assert_called_once_with("http://h", api_key="k")

    def test_llamacpp_uses_v1_models(self, _tg, _api) -> None:
        with patch.object(
            model_list, "_fetch_loaded_model_from_oai_models", return_value="m.gguf",
        ):
            loaded = model_list.sync_resolve_loaded_model("http://h", "llamacpp")
        assert loaded == "m.gguf"


def _arch(*modalities: str) -> dict:
    return {"input_modalities": list(modalities), "output_modalities": ["text"]}


class TestVisionParsing:
    def test_sole_model_with_image_modality(self) -> None:
        body = {"data": [{"id": "qwen.gguf", "architecture": _arch("text", "image")}]}
        assert model_list._vision_from_oai_models_body(body) is True

    def test_sole_model_text_only(self) -> None:
        body = {"data": [{"id": "m.gguf", "architecture": _arch("text")}]}
        assert model_list._vision_from_oai_models_body(body) is False

    def test_router_uses_loaded_entry(self) -> None:
        body = {
            "data": [
                {
                    "id": "vl",
                    "status": {"value": "unloaded"},
                    "architecture": _arch("text", "image"),
                },
                {
                    "id": "txt",
                    "status": {"value": "loaded"},
                    "architecture": _arch("text"),
                },
            ],
        }
        assert model_list._vision_from_oai_models_body(body) is False

    def test_router_nothing_loaded_is_unknown(self) -> None:
        unloaded = {"value": "unloaded"}
        body = {
            "data": [
                {"id": "a", "status": unloaded, "architecture": _arch("text")},
                {"id": "b", "status": unloaded, "architecture": _arch("text")},
            ],
        }
        assert model_list._vision_from_oai_models_body(body) is None

    def test_missing_architecture_is_unknown(self) -> None:
        assert model_list._vision_from_oai_models_body({"data": [{"id": "m"}]}) is None
        assert model_list._vision_from_oai_models_body({}) is None

    def test_llamacpp_props(self) -> None:
        assert model_list._vision_from_llamacpp_props({"modalities": {"vision": True}})
        assert (
            model_list._vision_from_llamacpp_props({"modalities": {"vision": False}})
            is False
        )
        assert model_list._vision_from_llamacpp_props({}) is None

    def test_lm_studio_loaded_capabilities(self) -> None:
        body = {
            "models": [
                {
                    "key": "idle-vl",
                    "loaded_instances": [],
                    "capabilities": {"vision": True},
                },
                {
                    "key": "active",
                    "loaded_instances": [{"id": "active"}],
                    "capabilities": {"vision": False},
                },
            ],
        }
        assert model_list._vision_from_lm_studio_rest(body) is False

    def test_lm_studio_nothing_loaded_is_unknown(self) -> None:
        body = {
            "models": [
                {"key": "vl", "loaded_instances": [], "capabilities": {"vision": True}},
            ],
        }
        assert model_list._vision_from_lm_studio_rest(body) is None


@patch("config.auth.get_api_key", return_value=None)
@patch("config.auth.get_textgen_auth_keys", return_value=(None, None))
class TestSyncResolveVision:
    def test_openai_and_textgen_do_not_probe(self, _tg, _api) -> None:
        with patch.object(model_list, "_fetch_json") as fetch:
            assert model_list.sync_resolve_vision("http://h", "openai") is None
            assert model_list.sync_resolve_vision("http://h", "text_gen_webui") is None
        fetch.assert_not_called()

    def test_lm_studio_reads_rest_models(self, _tg, _api) -> None:
        body = {
            "models": [
                {
                    "key": "vl",
                    "loaded_instances": [{"id": "vl"}],
                    "capabilities": {"vision": True},
                },
            ],
        }
        with patch.object(model_list, "_fetch_json", return_value=body) as fetch:
            assert model_list.sync_resolve_vision("http://h", "lm_studio") is True
        assert fetch.call_args[0][1] == "/api/v1/models"

    def test_llamacpp_architecture_skips_props(self, _tg, _api) -> None:
        body = {"data": [{"id": "m", "architecture": _arch("text", "image")}]}
        with patch.object(model_list, "_fetch_json", return_value=body) as fetch:
            assert model_list.sync_resolve_vision("http://h", "llamacpp") is True
        assert [c[0][1] for c in fetch.call_args_list] == ["/v1/models"]

    def test_older_llamacpp_falls_back_to_props(self, _tg, _api) -> None:
        responses = {
            "/v1/models": {"data": [{"id": "m"}]},
            "/props": {"modalities": {"vision": True}},
        }
        with patch.object(
            model_list,
            "_fetch_json",
            side_effect=lambda _u, path, *_a, **_k: responses[path],
        ):
            assert model_list.sync_resolve_vision("http://h", "generic") is True

    def test_unreachable_host_is_unknown(self, _tg, _api) -> None:
        with patch.object(model_list, "_fetch_json", return_value=None):
            assert model_list.sync_resolve_vision("http://h", "llamacpp") is None

