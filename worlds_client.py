"""
WorldsClient - Client for running CUA Benchmark sessions via Chronos API.

This client allows Task Gen to launch sessions using the Plato v2 SDK's
CUA Benchmarker World, enabling synthetic task generation on actual websites.

Based on the sandbox implementation at sandbox/worlds_client/worlds_client.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import httpx
from dotenv import load_dotenv

# Import Chronos API models and functions from plato SDK
from plato.chronos.api.jobs import launch_job
from plato.chronos.api.sessions import (
    get_session,
    get_session_logs,
    get_session_status,
)
from plato.chronos.errors import APIError
from plato.chronos.models import (
    LaunchJobRequest,
    LaunchJobResponse,
    SessionLogsResponse,
    SessionResponse,
    SessionStatusResponse,
    VMResources,
    WorldConfig,
    WorldRuntimeConfig,
)

load_dotenv()

logger = logging.getLogger(__name__)


class WorldsClient:
    """
    Client for launching and managing CUA Benchmark sessions via Chronos.

    This client is used by synthetic workflows to run Stage 1 (template generation)
    and Stage 2 (testcase generation) on actual websites using the CUA Benchmarker World.

    Usage:
        async with WorldsClient() as client:
            result = await client.launch(
                envs=[{"type": "artifact", "artifact_id": "...", "alias": "myapp"}],
                instruction="Explore the application and identify task templates...",
                agent_config={"model_name": "anthropic/claude-opus-4-5"},
            )
            final = await client.wait_for_completion(result["session_id"])
            output = await client.get_agent_output(result["session_id"])
    """

    def __init__(
        self,
        api_key: str | None = None,
        chronos_url: str | None = None,
    ):
        """Initialize the WorldsClient.

        Args:
            api_key: Plato API key. Defaults to PLATO_API_KEY env var.
            chronos_url: Chronos API URL. Defaults to CHRONOS_URL env var or https://chronos.plato.so
        """
        self.api_key = api_key or os.environ.get("PLATO_API_KEY")
        if not self.api_key:
            raise ValueError(
                "api_key is required. Pass it directly or set PLATO_API_KEY env var."
            )

        self.chronos_url = (
            chronos_url
            or os.environ.get("CHRONOS_URL")
            or "https://chronos.plato.so"
        ).rstrip("/")

        self._http: httpx.AsyncClient | None = None
        logger.info(f"WorldsClient initialized with chronos_url={self.chronos_url}")

    async def __aenter__(self) -> "WorldsClient":
        """Async context manager entry."""
        self._http = httpx.AsyncClient(
            base_url=self.chronos_url,
            timeout=httpx.Timeout(120.0),
        )
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        if self._http:
            await self._http.aclose()
            self._http = None

    def _ensure_http(self) -> httpx.AsyncClient:
        """Ensure the HTTP client is initialized."""
        if self._http is None:
            raise RuntimeError(
                "WorldsClient must be used as async context manager: "
                "async with WorldsClient() as client: ..."
            )
        return self._http

    async def _retry_on_transient(
        self,
        fn,
        *args,
        max_retries: int = 8,
        base_delay: float = 10.0,
        max_delay: float = 30.0,
        retryable_codes: set[int] = frozenset({502, 503, 429}),
        **kwargs,
    ) -> Any:
        """Retry an async SDK call on transient HTTP errors with exponential backoff.

        Retries up to max_retries times for 502/503/429 errors.
        Backoff: 10s, 20s, 30s, 30s, ... (~3.5 min total window with defaults).
        Non-retryable errors propagate immediately.
        """
        for attempt in range(max_retries + 1):
            try:
                return await fn(*args, **kwargs)
            except APIError as e:
                if e.status_code not in retryable_codes or attempt == max_retries:
                    raise
                delay = min(base_delay * (2 ** attempt), max_delay)
                logger.warning(
                    f"Transient error (HTTP {e.status_code}), "
                    f"retry {attempt + 1}/{max_retries} in {delay:.0f}s"
                )
                await asyncio.sleep(delay)

    async def launch(
        self,
        envs: list[dict[str, Any]],
        instruction: str,
        agent_image: str = "computer-use-agent:3.2.0",
        agent_config: dict[str, Any] | None = None,
        world_package: str = "plato-world-cua-benchmark:3.0.15",
        runtime: dict[str, Any] | None = None,
        agent_runtime: dict[str, Any] | None = None,
        version: str = "2",
        task_id: str | None = None,
        login_flow: bool = False,
        instruction_mode: bool = True,
        skip_chrome_autostart: bool = False,
        record_session: bool = True,
        start_url: str | None = None,
        chrome_session_snapshot: str | None = None,
        use_extension_recorder: bool = True,
    ) -> dict[str, Any]:
        """
        Launch a CUA Benchmark session.

        Args:
            envs: List of environment configs. Each env can be:
                  - {"type": "artifact", "artifact_id": "...", "alias": "..."}
                  - {"type": "simulator", "simulator": "...", "alias": "..."}
            instruction: The instruction/prompt for the agent (template/testcase generation)
            agent_image: Agent Docker image (default: computer-use-agent:3.2.0)
            agent_config: Agent configuration dict (e.g., {"model_name": "anthropic/claude-opus-4-5"})
            world_package: World package name with version
            runtime: Optional VM runtime config dict, e.g. {"type": "vm", "vm": {"cpus": 2, "memory": 4096, "timeout": 3600}}
            agent_runtime: Optional agent VM runtime config dict, e.g. {"type": "vm", "vm": {"cpus": 5, "memory": 8192, "timeout": 3600}}
            version: SDK version ("1" or "2", default: "2")
            task_id: Optional Plato task ID (alternative to instruction for existing tasks)
            login_flow: Whether to run login flow before agent (default: True)
            instruction_mode: Skip evaluation and return raw agent output (default: True)
            skip_chrome_autostart: Skip Chrome autostart in container (default: False)
            record_session: Enable session recording (default: False)
            start_url: Optional URL to open in Chrome before agent starts (default: None)
            chrome_session_snapshot: S3 URL for Chrome profile snapshot (default: None)
            use_extension_recorder: Enable extension recorder for session recording (default: True)

        Returns:
            Dict with session_id, plato_session_id, and status
        """
        if not instruction and not task_id:
            raise ValueError("Either instruction or task_id must be provided")

        # Build world_config matching the CUA Benchmark World structure
        world_config: dict[str, Any] = {
            "version": version,
            "instruction_mode": instruction_mode,
            "envs": envs,
            "agent": {
                "package": agent_image,
                "config": agent_config or {},
            },
            "login_flow": login_flow,
            "skip_chrome_autostart": skip_chrome_autostart,
            "record_session": record_session,
        }

        # Add agent runtime if provided
        if agent_runtime:
            world_config["agent"]["runtime"] = agent_runtime

        # Add task_id or instruction
        if task_id:
            world_config["task_id"] = task_id
        if instruction:
            world_config["instruction"] = instruction

        # Add start_url if provided
        if start_url:
            world_config["start_url"] = start_url

        # Add extension recorder setting to agent config
        world_config["agent"]["config"]["use_extension_recorder"] = use_extension_recorder

        # Add chrome session snapshot if provided
        if chrome_session_snapshot:
            world_config["agent"]["config"]["chrome_session_snapshot"] = chrome_session_snapshot

        # Always add plato_api_key for fetching tasks and other API calls
        world_config["plato_api_key"] = self.api_key

        # Auto-add API keys from environment if not provided in agent_config
        if agent_config:
            model_name = agent_config.get("model_name", "")
            if model_name:
                provider = model_name.split("/")[0] if "/" in model_name else ""
                if provider == "anthropic" and "anthropic_api_key" not in agent_config:
                    api_key = os.environ.get("ANTHROPIC_API_KEY")
                    if api_key:
                        world_config["agent"]["config"]["anthropic_api_key"] = api_key
                elif provider == "gemini" and "gemini_api_key" not in agent_config:
                    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
                    if api_key:
                        world_config["agent"]["config"]["gemini_api_key"] = api_key
                elif provider == "openai" and "openai_api_key" not in agent_config:
                    api_key = os.environ.get("OPENAI_API_KEY")
                    if api_key:
                        world_config["agent"]["config"]["openai_api_key"] = api_key

        # Auto-add AWS credentials for session recording OR chrome session snapshot
        # Both features need AWS creds: recording uploads to S3, snapshot downloads from S3
        needs_aws_creds = record_session or chrome_session_snapshot
        if needs_aws_creds:
            config = world_config["agent"]["config"]
            if "envgen_aws_access_key_id" not in config:
                aws_key = os.environ.get("AWS_ACCESS_KEY_ID")
                if aws_key:
                    config["envgen_aws_access_key_id"] = aws_key
            if "envgen_aws_secret_access_key" not in config:
                aws_secret = os.environ.get("AWS_SECRET_ACCESS_KEY")
                if aws_secret:
                    config["envgen_aws_secret_access_key"] = aws_secret
            if "envgen_aws_session_token" not in config:
                aws_token = os.environ.get("AWS_SESSION_TOKEN")
                if aws_token:
                    config["envgen_aws_session_token"] = aws_token
            if "envgen_aws_region" not in config:
                config["envgen_aws_region"] = os.environ.get("AWS_REGION", "us-west-1")
            if "envgen_s3_bucket" not in config:
                config["envgen_s3_bucket"] = os.environ.get(
                    "PLATO_S3_BUCKET", "plato-browser-session-data-prod"
                )

        # Launch using Chronos API
        http = self._ensure_http()

        # Build runtime config if provided
        world_runtime = None
        if runtime:
            vm_cfg = runtime.get("vm")
            world_runtime = WorldRuntimeConfig(
                type=runtime.get("type", "vm"),
                vm=VMResources(**vm_cfg) if vm_cfg else None,
            )

        request = LaunchJobRequest(
            world=WorldConfig(
                package=world_package,
                runtime=world_runtime,
                config=world_config,
            ),
        )

        # Log key launch parameters for debugging CDP/config issues
        agent_cfg = world_config.get("agent", {}).get("config", {})
        logger.info(
            f"Launching CUA Benchmark session: "
            f"envs={len(envs)}, "
            f"world_package={world_package}, "
            f"agent_image={world_config.get('agent', {}).get('package')}, "
            f"record_session={record_session}, "
            f"start_url={bool(start_url)}, "
            f"login_flow={login_flow}, "
            f"chrome_session_snapshot={bool(chrome_session_snapshot)}, "
            f"use_extension_recorder={use_extension_recorder}, "
            f"has_aws_creds={bool(agent_cfg.get('envgen_aws_access_key_id'))}, "
            f"model={agent_cfg.get('model_name')}"
        )

        response: LaunchJobResponse = await self._retry_on_transient(
            launch_job.asyncio,
            client=http,
            body=request,
            x_api_key=self.api_key,
        )

        logger.info(f"Session launched: {response.session_id}")

        return {
            "session_id": response.session_id,
            "plato_session_id": response.plato_session_id,
        }

    async def wait_for_completion(
        self,
        session_id: str,
        timeout: float = 1800.0,
        poll_interval: float = 5.0,
    ) -> dict[str, Any]:
        """
        Wait for a session to complete.

        Args:
            session_id: Chronos session ID from launch()
            timeout: Maximum time to wait in seconds (default: 30 minutes)
            poll_interval: Time between status checks (default: 5 seconds)

        Returns:
            Dict with session_id, plato_session_id, status, and error (if any)
        """
        http = self._ensure_http()
        terminal_statuses = {"completed", "failed", "cancelled", "error"}
        elapsed = 0.0

        logger.info(f"Waiting for session {session_id} to complete (timeout: {timeout}s)")

        while elapsed < timeout:
            status_response: SessionStatusResponse = await self._retry_on_transient(
                get_session_status.asyncio,
                client=http,
                public_id=session_id,
                x_api_key=self.api_key,
            )

            if status_response.status in terminal_statuses:
                # Try to get full details
                plato_session_id = None
                error_message = status_response.status_reason if status_response.status == "failed" else None

                try:
                    details: SessionResponse = await get_session.asyncio(
                        client=http,
                        public_id=session_id,
                        x_api_key=self.api_key,
                    )
                    plato_session_id = details.plato_session_id
                    if not error_message and details.status_reason:
                        error_message = details.status_reason
                except Exception:
                    # If validation fails, try to extract from raw JSON
                    try:
                        response = await http.get(
                            f"/api/sessions/{session_id}",
                            headers={"X-API-Key": self.api_key},
                        )
                        response.raise_for_status()
                        data = response.json()
                        plato_session_id = data.get("plato_session_id")
                        if not error_message and data.get("status_reason"):
                            error_message = data.get("status_reason")
                    except Exception:
                        pass

                logger.info(f"Session {session_id} completed with status: {status_response.status}")

                return {
                    "session_id": session_id,
                    "plato_session_id": plato_session_id,
                    "status": status_response.status,
                    "error": error_message,
                }

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

            # Log progress every 30 seconds
            if elapsed % 30 < poll_interval:
                logger.debug(f"Session {session_id} still running ({elapsed:.0f}s elapsed)")

        raise TimeoutError(f"Session {session_id} did not complete within {timeout} seconds")

    async def get_agent_output(self, session_id: str) -> str | None:
        """
        Extract agent output from session logs.

        Looks for atif.session.result attribute in the session OTel span.

        Args:
            session_id: Chronos session ID from launch()

        Returns:
            Agent output string, or None if not found
        """
        try:
            http = self._ensure_http()
            logs_response: SessionLogsResponse = await self._retry_on_transient(
                get_session_logs.asyncio,
                client=http,
                public_id=session_id,
                limit=10000,
                x_api_key=self.api_key,
            )
            logs = logs_response.logs or []

            def _get_log_field(log_entry, field: str):
                """Access a log entry field, handling both dict and object types."""
                if isinstance(log_entry, dict):
                    return log_entry.get(field)
                return getattr(log_entry, field, None)

            def _return_result(result, source: str) -> str:
                """Convert a result value to a string for downstream parsing."""
                if isinstance(result, (dict, list)):
                    logger.info(
                        f"Agent output for session {session_id} ({source}) is {type(result).__name__}, "
                        f"converting to JSON string. Keys: {list(result.keys()) if isinstance(result, dict) else 'N/A'}"
                    )
                    return json.dumps(result)
                output_str = str(result)
                logger.info(
                    f"Agent output for session {session_id} ({source}) "
                    f"(type={type(result).__name__}, len={len(output_str)}): "
                    f"{output_str[:500]}"
                )
                return output_str

            # Primary: look for computer_use.result on computer_use_session spans
            for log in reversed(logs):
                log_name = _get_log_field(log, "name")
                log_attrs = _get_log_field(log, "attributes")
                if log_name == "computer_use_session" and log_attrs:
                    result = log_attrs.get("computer_use.result")
                    if result:
                        return _return_result(result, "computer_use.result")

            # Fallback: look for atif.session.result on session spans
            for log in reversed(logs):
                log_name = _get_log_field(log, "name")
                log_attrs = _get_log_field(log, "attributes")
                if log_name == "session" and log_attrs:
                    result = log_attrs.get("atif.session.result")
                    if result:
                        return _return_result(result, "atif.session.result")

            logger.debug(f"No agent output found in session {session_id} logs")
            return None
        except Exception as e:
            logger.warning(f"Failed to get agent output from session {session_id}: {e}")
            return None

    async def get_primary_session_id(self, session_id: str) -> str | None:
        """
        Extract primary session ID (V1 or V2) from session logs.

        The world logs the primary session ID in these formats:
        - "Session (completed): <session_id>" - at end of task execution
        - "V1 session created: <session_id>" - specifically for V1 sessions

        Args:
            session_id: Chronos session ID from launch()

        Returns:
            Primary session ID (V1 or V2), or None if not found
        """
        try:
            http = self._ensure_http()
            logs_response: SessionLogsResponse = await self._retry_on_transient(
                get_session_logs.asyncio,
                client=http,
                public_id=session_id,
                limit=10000,
                x_api_key=self.api_key,
            )
            logs = logs_response.logs or []

            # Search for log spans containing session ID
            # Log items are raw dicts from the JSON response (logs is list[Any])
            for log in reversed(logs):  # Check from most recent
                log_name = log.get("name") if isinstance(log, dict) else getattr(log, "name", None)
                log_attrs = log.get("attributes") if isinstance(log, dict) else getattr(log, "attributes", None)
                if log_name == "log.info" and log_attrs:
                    message = log_attrs.get("log.message", "")

                    # Look for "Session (completed): <id>" pattern
                    if "Session (completed):" in message:
                        return message.split(": ")[-1].strip()

                    # Or "V1 session created: <id>" pattern
                    if "V1 session created:" in message:
                        return message.split(": ")[-1].strip()

            return None
        except Exception as e:
            logger.warning(f"Failed to get primary session ID from session {session_id}: {e}")
            return None


# Convenience function for one-off session execution
async def run_synthetic_session(
    envs: list[dict[str, Any]],
    instruction: str,
    agent_config: dict[str, Any] | None = None,
    timeout: float = 1800.0,
    record_session: bool = False,
) -> dict[str, Any]:
    """
    Convenience function to run a single synthetic session and get the result.

    Args:
        envs: List of environment configs
        instruction: The instruction/prompt for the agent
        agent_config: Optional agent configuration
        timeout: Maximum time to wait for completion
        record_session: Whether to record the session

    Returns:
        Dict with session_id, status, agent_output, and any error
    """
    async with WorldsClient() as client:
        launch_result = await client.launch(
            envs=envs,
            instruction=instruction,
            agent_config=agent_config,
            record_session=record_session,
        )

        session_id = launch_result["session_id"]

        completion_result = await client.wait_for_completion(session_id, timeout=timeout)

        agent_output = await client.get_agent_output(session_id)
        primary_session_id = await client.get_primary_session_id(session_id)

        return {
            "session_id": session_id,
            "plato_session_id": completion_result.get("plato_session_id"),
            "primary_session_id": primary_session_id,
            "status": completion_result["status"],
            "error": completion_result.get("error"),
            "agent_output": agent_output,
        }
