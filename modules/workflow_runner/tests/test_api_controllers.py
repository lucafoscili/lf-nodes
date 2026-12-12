#!/usr/bin/env python3
"""
Tests for API controller enhancements
"""
import asyncio
import base64
import json
from unittest.mock import patch, MagicMock, AsyncMock

import pytest
from aiohttp import web

# import shared test utils from this helpers package
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location(
    "test_utils",
    str(pathlib.Path(__file__).resolve().parent / "helpers" / "test_utils.py"),
)
test_utils = importlib.util.module_from_spec(spec)
spec.loader.exec_module(test_utils)

find_workflow_runner_base = test_utils.find_workflow_runner_base
link_synthetic_package = test_utils.link_synthetic_package


def load_api_controllers_module():
    """Dynamically load the controllers.api_controllers module for tests."""
    import sys
    import types

    base = find_workflow_runner_base(__file__)

    # Preload package structure entries
    pkg_prefix = "lf_nodes.modules.workflow_runner"
    pkg_parts = [
        "lf_nodes", "lf_nodes.modules", "lf_nodes.modules.workflow_runner",
        "lf_nodes.modules.workflow_runner.controllers",
        "lf_nodes.modules.workflow_runner.services",
        "lf_nodes.modules.workflow_runner.utils"
    ]
    for p in pkg_parts:
        if p not in sys.modules:
            sys.modules[p] = types.ModuleType(p)
    link_synthetic_package(pkg_parts)

    # Set up controllers as a package
    controllers_mod = types.ModuleType("lf_nodes.modules.workflow_runner.controllers")
    sys.modules["lf_nodes.modules.workflow_runner.controllers"] = controllers_mod

    # Set up utils as a package
    utils_mod = types.ModuleType("lf_nodes.modules.workflow_runner.utils")
    sys.modules["lf_nodes.modules.workflow_runner.utils"] = utils_mod

    # Set up all service mocks before loading other modules
    auth_service_mock = MagicMock()
    auth_service_mock.create_server_session = MagicMock()
    auth_service_mock._require_auth = MagicMock()
    auth_service_mock._verify_token_and_email = MagicMock()
    auth_service_mock._ENABLE_GOOGLE_OAUTH = False
    auth_service_mock._WF_DEBUG = False
    sys.modules["lf_nodes.modules.workflow_runner.services.auth_service"] = auth_service_mock

    executor_mock = MagicMock()
    executor_mock.WorkflowPreparationError = Exception
    executor_mock.execute_workflow = MagicMock()
    sys.modules["lf_nodes.modules.workflow_runner.services.executor"] = executor_mock

    job_service_mock = MagicMock()
    job_service_mock.get_job_status = MagicMock()
    sys.modules["lf_nodes.modules.workflow_runner.services.job_service"] = job_service_mock

    job_store_mock = MagicMock()
    job_store_mock.get_job = MagicMock()
    job_store_mock.update_job = MagicMock()
    sys.modules["lf_nodes.modules.workflow_runner.services.job_store"] = job_store_mock

    run_service_mock = MagicMock()
    run_service_mock.run_workflow = MagicMock()
    sys.modules["lf_nodes.modules.workflow_runner.services.run_service"] = run_service_mock

    sequence_runtime_mock = MagicMock()
    sequence_runtime_mock.is_sequence_child_job = MagicMock(return_value=False)
    sys.modules[
        "lf_nodes.modules.workflow_runner.services.sequence_runtime"
    ] = sequence_runtime_mock

    # The job contracts are dependency-free: the controller writes a failed
    # run's error through the real one, never a mock of it.
    contracts_name = "lf_nodes.modules.workflow_runner.services.job_contracts"
    contracts_spec = importlib.util.spec_from_file_location(
        contracts_name, base / "services" / "job_contracts.py"
    )
    contracts_mod = importlib.util.module_from_spec(contracts_spec)
    sys.modules[contracts_name] = contracts_mod
    contracts_spec.loader.exec_module(contracts_mod)

    class WorkflowHasNoDownloadableGraphError(LookupError):
        code = "workflow_has_no_downloadable_graph"

        def __init__(self, workflow_id):
            self.workflow_id = workflow_id
            super().__init__(self.code)

    workflow_service_mock = MagicMock()
    workflow_service_mock.list_workflows = MagicMock()
    workflow_service_mock.get_workflow_content = MagicMock()
    workflow_service_mock.WorkflowHasNoDownloadableGraphError = (
        WorkflowHasNoDownloadableGraphError
    )
    sys.modules["lf_nodes.modules.workflow_runner.services.workflow_service"] = workflow_service_mock

    # Set up _helpers mock
    helpers_mock = MagicMock()
    helpers_mock.parse_json_body = MagicMock()
    helpers_mock.get_owner_from_request = MagicMock()
    helpers_mock.serialize_job = MagicMock(side_effect=lambda job, **kwargs: job)  # Return the job as-is
    helpers_mock.write_sse_event = MagicMock()
    helpers_mock.create_and_set_session_cookie = MagicMock()
    helpers_mock.extract_base64_data_from_result = MagicMock(side_effect=lambda result: ("image/png", base64.b64encode(b'mock_png_data').decode('utf-8')) if result and result.get("body", {}).get("payload", {}).get("history", {}).get("outputs") else None)
    sys.modules["lf_nodes.modules.workflow_runner.controllers._helpers"] = helpers_mock

    # Set up config mock
    config_mock = MagicMock()
    config_mock.get_settings = MagicMock(return_value=MagicMock(COMFY_BACKEND_URL="http://127.0.0.1:8188"))
    sys.modules["lf_nodes.modules.workflow_runner.config"] = config_mock

    # Load required modules
    required_modules = {
        "utils.env": "env",
        "utils.constants": "constants",
        "services.auth_service": "auth_service",
        "services.executor": "executor",
        "services.job_service": "job_service",
        "services.job_store": "job_store",
        "services.run_service": "run_service",
        "services.workflow_service": "workflow_service",
        "controllers._helpers": "_helpers",
        "utils.serialize": "serialize",
        "config": "config"
    }

    for mod_key, mod_name in required_modules.items():
        mod_path = base / mod_key.replace(".", "/") / f"{mod_name}.py"
        try:
            spec = importlib.util.spec_from_file_location(
                f"{pkg_prefix}.{mod_key}.{mod_name}", str(mod_path)
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sys.modules[f"{pkg_prefix}.{mod_key}.{mod_name}"] = mod
        except Exception:
            # Create mock modules for testing with required attributes
            mock_mod = MagicMock()
            if mod_key == "services.auth_service":
                # Set up auth_service mock with required functions/variables
                mock_mod.create_server_session = MagicMock()
                mock_mod._require_auth = MagicMock()
                mock_mod._verify_token_and_email = MagicMock()
                mock_mod._ENABLE_GOOGLE_OAUTH = False
                mock_mod._WF_DEBUG = False
            elif mod_key == "services.executor":
                mock_mod.WorkflowPreparationError = Exception
                mock_mod.execute_workflow = MagicMock()
            elif mod_key == "services.job_service":
                mock_mod.get_job_status = MagicMock()
            elif mod_key == "services.job_store":
                mock_mod.get_job = MagicMock()
                mock_mod.update_job = MagicMock()
            elif mod_key == "services.run_service":
                mock_mod.run_workflow = MagicMock()
            elif mod_key == "services.workflow_service":
                mock_mod.list_workflows = MagicMock()
                mock_mod.get_workflow_content = MagicMock()
                mock_mod.WorkflowHasNoDownloadableGraphError = (
                    WorkflowHasNoDownloadableGraphError
                )
            elif mod_key == "controllers._helpers":
                mock_mod.extract_base64_data_from_result = MagicMock(return_value=("image/png", "mock_base64_data"))
                mock_mod.serialize_job = MagicMock()
            elif mod_key == "utils.serialize":
                mock_mod.serialize_job = MagicMock()
            elif mod_key == "config":
                mock_mod.get_settings = MagicMock(return_value=MagicMock(COMFY_BACKEND_URL="http://127.0.0.1:8188"))
            sys.modules[f"{pkg_prefix}.{mod_key}.{mod_name}"] = mock_mod

    link_synthetic_package(pkg_parts + [
        "lf_nodes.modules.workflow_runner.controllers._helpers",
    ])

    # Load the api_controllers module
    controllers_path = base / "controllers" / "api_controllers.py"
    spec = importlib.util.spec_from_file_location(
        f"{pkg_prefix}.controllers.api_controllers", str(controllers_path)
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestApiControllers:
    """Test cases for API controller enhancements."""

    @pytest.fixture
    def api_controllers(self):
        return load_api_controllers_module()

    @pytest.mark.asyncio
    async def test_get_workflow_controller_returns_block_graph(
        self,
        api_controllers,
    ):
        request = MagicMock()
        request.match_info = {"workflow_id": "example_block"}
        graph = {"1": {"class_type": "PreviewImage"}}

        with patch.object(
            api_controllers,
            "get_workflow_content",
            return_value=graph,
        ):
            response = await api_controllers.get_workflow_controller(request)

        assert response.status == 200
        assert json.loads(response.text) == graph

    @pytest.mark.asyncio
    async def test_get_workflow_controller_preserves_404_for_unknown_id(
        self,
        api_controllers,
    ):
        request = MagicMock()
        request.match_info = {"workflow_id": "unknown"}

        with patch.object(
            api_controllers,
            "get_workflow_content",
            return_value=None,
        ):
            response = await api_controllers.get_workflow_controller(request)

        assert response.status == 404
        assert response.text == "Workflow not found"

    @pytest.mark.asyncio
    async def test_get_workflow_controller_identifies_graph_free_orchestra(
        self,
        api_controllers,
    ):
        request = MagicMock()
        request.match_info = {"workflow_id": "example_orchestra"}
        error = api_controllers.WorkflowHasNoDownloadableGraphError(
            "example_orchestra"
        )

        with patch.object(
            api_controllers,
            "get_workflow_content",
            side_effect=error,
        ):
            response = await api_controllers.get_workflow_controller(request)

        assert response.status == 409
        assert json.loads(response.text) == {
            "detail": "workflow_has_no_downloadable_graph"
        }

    @pytest.mark.asyncio
    async def test_idle_sse_writes_heartbeat_then_keeps_waiting(
        self,
        api_controllers,
    ):
        """An elapsed heartbeat interval is simulated without a real sleep."""
        expected_event = {"run_id": "run-after-idle", "seq": 1}
        queue = MagicMock()
        queue.get.side_effect = [object(), object()]
        response = MagicMock()
        response.write = AsyncMock()
        wait_for = AsyncMock(
            side_effect=[asyncio.TimeoutError(), expected_event]
        )

        with patch.object(api_controllers.asyncio, "wait_for", wait_for):
            event = await api_controllers._wait_for_sse_event(queue, response)

        assert event == expected_event
        response.write.assert_awaited_once_with(b": heartbeat\n\n")
        assert wait_for.await_count == 2
        assert all(
            call.kwargs["timeout"]
            == api_controllers.SSE_HEARTBEAT_INTERVAL_SECONDS
            for call in wait_for.await_args_list
        )

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_success_with_data(self, api_controllers):
        """Test status controller returns data field for successful runs."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "test-run-123"}

        # Mock job status with successful result
        mock_job_status = {
            "run_id": "test-run-123",
            "status": "succeeded",
            "result": {
                "http_status": 200,
                "body": {
                    "payload": {
                        "history": {
                            "outputs": {
                                "1": {
                                    "images": [
                                        {
                                            "filename": "test.png",
                                            "subfolder": "",
                                            "type": "output"
                                        }
                                    ]
                                }
                            }
                        }
                    }
                }
            }
        }

        with patch('lf_nodes.modules.workflow_runner.controllers._helpers.folder_paths.get_directory_by_type', return_value='/tmp/output'), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.os.path.exists', return_value=True), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.PIL.Image.open') as mock_img_open, \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.builtins.open', MagicMock()):

            # Mock image processing
            mock_img = mock_img_open.return_value.__enter__.return_value
            mock_img.mode = 'RGB'
            mock_img.convert.return_value = mock_img

            # Mock get_job_status
            async def mock_get_job_status(run_id):
                return mock_job_status
            with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
                response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        assert response.content_type == "image/png"
        response_data = json.loads(response.text)

        assert response_data["run_id"] == "test-run-123"
        assert response_data["status"] == "succeeded"
        assert "data" in response_data
        # Data should be just the base64 string, not a data URL
        assert response_data["data"] == base64.b64encode(b'mock_png_data').decode('utf-8')

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_success_no_data(self, api_controllers):
        """Test status controller doesn't add data field when no images found."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "test-run-123"}

        # Mock job status with successful result but no images
        mock_job_status = {
            "run_id": "test-run-123",
            "status": "succeeded",
            "result": {
                "http_status": 200,
                "body": {
                    "payload": {
                        "history": {
                            "outputs": {}
                        }
                    }
                }
            }
        }

        # Mock get_job_status
        async def mock_get_job_status(run_id):
            return mock_job_status
        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)

        assert response_data["run_id"] == "test-run-123"
        assert response_data["status"] == "succeeded"
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_ready_status(self, api_controllers):
        """Test status controller handles 'ready' status."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "test-run-123"}

        # Mock job status with 'ready' status
        mock_job_status = {
            "run_id": "test-run-123",
            "status": "ready",
            "result": {
                "http_status": 200,
                "body": {
                    "payload": {
                        "history": {
                            "outputs": {
                                "1": {
                                    "images": [
                                        {
                                            "filename": "test.png",
                                            "subfolder": "",
                                            "type": "output"
                                        }
                                    ]
                                }
                            }
                        }
                    }
                }
            }
        }

        with patch('lf_nodes.modules.workflow_runner.controllers._helpers.folder_paths.get_directory_by_type', return_value='/tmp/output'), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.os.path.exists', return_value=True), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.PIL.Image.open') as mock_img_open, \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.builtins.open', MagicMock()):

            # Mock image processing
            mock_img = mock_img_open.return_value.__enter__.return_value
            mock_img.mode = 'RGB'
            mock_img.convert.return_value = mock_img

            # Mock get_job_status
            async def mock_get_job_status(run_id):
                return mock_job_status
            with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
                response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)

        assert response_data["run_id"] == "test-run-123"
        assert response_data["status"] == "ready"
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_pending_status(self, api_controllers):
        """Test status controller doesn't add data field for non-successful statuses."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "test-run-123"}

        # Mock job status with pending status
        mock_job_status = {
            "run_id": "test-run-123",
            "status": "pending",
            "result": None
        }

        # Mock get_job_status
        async def mock_get_job_status(run_id):
            return mock_job_status
        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)

        assert response_data["run_id"] == "test-run-123"
        assert response_data["status"] == "pending"
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_no_result(self, api_controllers):
        """Test status controller handles successful status with no result."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "test-run-123"}

        # Mock job status with successful status but no result
        mock_job_status = {
            "run_id": "test-run-123",
            "status": "succeeded",
            "result": None
        }

        # Mock get_job_status
        async def mock_get_job_status(run_id):
            return mock_job_status
        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)

        assert response_data["run_id"] == "test-run-123"
        assert response_data["status"] == "succeeded"
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_unknown_run_id(self, api_controllers):
        """Test status controller handles unknown run IDs."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "unknown-run"}

        # Mock get_job_status returning None
        async def mock_get_job_status(run_id):
            return None
        
        # Mock aiohttp session to simulate history fetch failure
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 404
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None
        
        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 404
        response_data = json.loads(response.text)
        assert response_data["detail"] == "run_not_found"

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_missing_run_id(self, api_controllers):
        """Test status controller handles missing run_id parameter."""
        # Mock request without run_id
        mock_request = MagicMock()
        mock_request.match_info = {}

        response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 400
        response_data = json.loads(response.text)
        assert response_data["detail"] == "missing_run_id"

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_headless_run_success(self, api_controllers):
        """Test status controller handles headless runs found in ComfyUI history with successful output."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "headless-run-123"}

        # Mock get_job_status returning None (not in DB)
        async def mock_get_job_status(run_id):
            return None

        # Mock aiohttp session (similar to working unknown_run_id test)
        from unittest.mock import AsyncMock
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value={
            "headless-run-123": {
                "status": {"completed": True},
                "outputs": {
                    "1": {
                        "images": [
                            {
                                "filename": "result.png",
                                "subfolder": "",
                                "type": "output"
                            }
                        ]
                    }
                }
            }
        })
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.get.return_value.__aexit__.return_value = None
        # Also need to mock the session context manager
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.folder_paths.get_directory_by_type', return_value='/tmp/output'), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.os.path.exists', return_value=True), \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.PIL.Image.open') as mock_img_open, \
             patch('lf_nodes.modules.workflow_runner.controllers._helpers.builtins.open', MagicMock()):

            # Mock image processing
            mock_img = mock_img_open.return_value.__enter__.return_value
            mock_img.mode = 'RGB'
            mock_img.convert.return_value = mock_img

            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        assert response.content_type == "image/png"
        response_data = json.loads(response.text)
        assert "data" in response_data
        assert response_data["data"] == base64.b64encode(b'mock_png_data').decode('utf-8')

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_headless_audio_detail_returns_preview(self, api_controllers):
        """Audio-only headless detail responses expose bounded descriptors, not audio bytes."""
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "headless-audio-123"}

        async def mock_get_job_status(run_id):
            return None

        from unittest.mock import AsyncMock
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value={
            "headless-audio-123": {
                "status": {"completed": True},
                "outputs": {
                    "remix": {
                        "audio": [
                            {
                                "filename": "remix.wav",
                                "subfolder": "",
                                "type": "output",
                            }
                        ]
                    }
                }
            }
        })
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.get.return_value.__aexit__.return_value = None
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session), \
             patch.object(api_controllers, 'extract_base64_data_from_result', return_value=None), \
             patch.object(api_controllers, 'build_output_preview', return_value={
                 "remix": {
                     "audios": [{
                         "filename": "remix.wav",
                         "subfolder": "",
                         "type": "output",
                         "url": "/view?filename=remix.wav&type=output",
                     }]
                 }
             }):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)
        assert response_data["run_id"] == "headless-audio-123"
        assert response_data["status"] == "succeeded"
        assert "data" not in response_data
        assert response_data["outputs"]["remix"]["audios"][0]["filename"] == "remix.wav"
        assert "remix.wav" in response.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("run_id", "preview"),
        (
            (
                "headless-video-123",
                {
                    "save": {
                        "images": [
                            {
                                "filename": "orbit.mp4",
                                "subfolder": "renders",
                                "type": "output",
                                "url": "/view?filename=orbit.mp4&subfolder=renders&type=output",
                            }
                        ]
                    }
                },
            ),
            (
                "headless-model-123",
                {
                    "save": {
                        "3d": [
                            {
                                "filename": "asset.glb",
                                "subfolder": "models",
                                "type": "output",
                                "url": "/view?filename=asset.glb&subfolder=models&type=output",
                            }
                        ]
                    }
                },
            ),
        ),
    )
    async def test_get_workflow_status_controller_headless_binary_detail_returns_preview(
        self,
        api_controllers,
        run_id,
        preview,
    ):
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": run_id}

        async def mock_get_job_status(_run_id):
            return None

        from unittest.mock import AsyncMock

        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(
            return_value={
                run_id: {
                    "status": {"completed": True},
                    "outputs": {"save": {"value": "binary artifact"}},
                }
            }
        )
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.get.return_value.__aexit__.return_value = None
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session), \
             patch.object(api_controllers, 'extract_base64_data_from_result', return_value=None), \
             patch.object(api_controllers, 'build_output_preview', return_value=preview):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)
        assert response_data["run_id"] == run_id
        assert response_data["status"] == "succeeded"
        assert response_data["outputs"] == preview
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_headless_registered_glb_detail_uses_real_bounded_preview(
        self,
        api_controllers,
    ):
        from modules.workflow_runner.utils.serialize import build_output_preview

        run_id = "headless-registered-glb"
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": run_id}

        async def mock_get_job_status(_run_id):
            return None

        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(
            return_value={
                run_id: {
                    "status": {"completed": True},
                    "outputs": {
                        "register": {
                            "lf_output": [
                                {
                                    "file_names": [
                                        "LF_Nodes/TRELLIS2/seed-42.glb"
                                    ]
                                }
                            ]
                        }
                    },
                }
            }
        )
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.get.return_value.__aexit__.return_value = None
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(
            api_controllers,
            'get_job_status',
            side_effect=mock_get_job_status,
        ), patch(
            'aiohttp.ClientSession',
            return_value=mock_session,
        ), patch.object(
            api_controllers,
            'extract_base64_data_from_result',
            return_value=None,
        ), patch.object(
            api_controllers,
            'build_output_preview',
            side_effect=build_output_preview,
        ):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)
        assert response_data == {
            "run_id": run_id,
            "status": "succeeded",
            "seq": 0,
            "outputs": {
                "register": {
                    "3d": [
                        {
                            "filename": "seed-42.glb",
                            "subfolder": "LF_Nodes/TRELLIS2",
                            "type": "output",
                            "url": (
                                "/view?filename=seed-42.glb&"
                                "subfolder=LF_Nodes%2FTRELLIS2&type=output"
                            ),
                        }
                    ]
                }
            },
        }

    @pytest.mark.asyncio
    async def test_run_detail_adds_opaque_artifacts_without_host_paths(self, api_controllers):
        import sys
        import types

        request = MagicMock()
        request.match_info = {"run_id": "source-run"}
        result = {
            "http_status": 200,
            "body": {"payload": {"history": {"outputs": {"42": {"value": "ok"}}}}},
        }

        async def mock_get_job_status(_run_id):
            return {"run_id": "source-run", "status": "succeeded", "result": result}

        artifact_module = types.ModuleType(
            "lf_nodes.modules.workflow_runner.services.remix_inputs"
        )
        artifact_module.project_public_output_artifacts = MagicMock(
            return_value=[
                {
                    "schema": "lf.workflow-artifact.v1",
                    "reference": {
                        "schema": "lf.workflow-artifact-ref.v1",
                        "sourceRunId": "source-run",
                        "artifactId": "a" * 64,
                        "filename": "candidate.png",
                    },
                    "filename": "candidate.png",
                    "nodeId": "42",
                    "mediaType": "image/png",
                    "available": True,
                }
            ]
        )
        module_name = "lf_nodes.modules.workflow_runner.services.remix_inputs"
        with patch.object(api_controllers, "get_job_status", side_effect=mock_get_job_status), patch.dict(
            sys.modules,
            {module_name: artifact_module},
        ):
            response = await api_controllers.get_workflow_status_controller(request)

        body = json.loads(response.text)
        assert body["artifacts"][0]["reference"]["artifactId"] == "a" * 64
        assert "C:\\" not in response.text
        assert "/home/" not in response.text

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_headless_run_no_outputs(self, api_controllers):
        """Test status controller handles headless runs found in ComfyUI history with no outputs."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "headless-run-456"}

        # Mock get_job_status returning None (not in DB)
        async def mock_get_job_status(run_id):
            return None

        # Mock aiohttp session (similar to working unknown_run_id test)
        from unittest.mock import AsyncMock
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value={
            "headless-run-456": {
                "status": {"completed": True},
                "outputs": {}
            }
        })
        mock_session.get.return_value.__aenter__.return_value = mock_response
        mock_session.get.return_value.__aexit__.return_value = None
        # Also need to mock the session context manager
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_pending_job_updated_from_history(self, api_controllers):
        """Test status controller handles pending jobs (existing functionality)."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "pending-run-789"}

        # Mock job status as pending
        mock_job_status = {
            "run_id": "pending-run-789",
            "status": "pending",
            "result": None
        }

        # Mock get_job_status
        async def mock_get_job_status(run_id):
            return mock_job_status

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 200
        response_data = json.loads(response.text)
        assert response_data["run_id"] == "pending-run-789"
        assert response_data["status"] == "pending"
        assert "data" not in response_data

    @pytest.mark.asyncio
    async def test_history_reconciliation_preserves_comfy_execution_error(self, api_controllers):
        """A wrapped Comfy history error remains failed with a user-safe detail."""
        from types import SimpleNamespace

        make_payload = lambda *, detail="", error_message=None, history=None, **_: {
            "payload": {
                "detail": detail,
                "error": {"message": error_message} if error_message else None,
                "history": history or {"outputs": {}},
            }
        }
        api_controllers._make_run_payload = make_payload
        api_controllers._sanitize_history = lambda value: {
            "outputs": value.get("outputs", {}),
        }
        api_controllers._extract_execution_error_message = lambda value: (
            "Sampler failed: out of memory"
        )
        api_controllers.job_store.JobStatus = SimpleNamespace(
            FAILED="failed", SUCCEEDED="succeeded"
        )
        api_controllers.job_store.set_job_status = AsyncMock()

        await api_controllers._update_job_status_from_history(
            "error-run-123",
            {
                "error-run-123": {
                    "status": {
                        "status_str": "error",
                        "completed": True,
                        "messages": [["execution_error", {"exception_message": "ignored"}]],
                    },
                    "outputs": {},
                }
            },
        )

        call = api_controllers.job_store.set_job_status.await_args
        assert call.args[:2] == ("error-run-123", "failed")
        # The job's error carries ComfyUI's message, not the bare code: a
        # caller reading only ``error`` (an orchestra's stage) learns why.
        assert call.kwargs["error"] == "execution_failed: Sampler failed: out of memory"
        assert call.kwargs["result"]["body"]["payload"]["detail"] == (
            "Sampler failed: out of memory"
        )

    @pytest.mark.asyncio
    async def test_get_workflow_status_controller_history_fetch_error(self, api_controllers):
        """Test status controller handles errors when fetching ComfyUI history."""
        # Mock request
        mock_request = MagicMock()
        mock_request.match_info = {"run_id": "error-run-999"}

        # Mock get_job_status returning None (not in DB)
        async def mock_get_job_status(run_id):
            return None

        # Mock aiohttp session to raise exception
        mock_session = MagicMock()
        mock_session.get.side_effect = Exception("Connection failed")
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None

        with patch.object(api_controllers, 'get_job_status', side_effect=mock_get_job_status), \
             patch('aiohttp.ClientSession', return_value=mock_session):
            response = await api_controllers.get_workflow_status_controller(mock_request)

        assert response.status == 404
        response_data = json.loads(response.text)
        assert response_data["detail"] == "Headless run not found"
