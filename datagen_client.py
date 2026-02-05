"""
Datagen API Client.

Async client for interacting with the Datagen tRPC API.
Provides session management, messaging, and artifact retrieval.

Environment Variables Required:
    DATAGEN_API_KEY: Service API key
    DATAGEN_USER_EMAIL: User email for authentication
    DATAGEN_PLATO_API_KEY: Plato organization API key
    DATAGEN_BASE_URL: Base URL (defaults to https://cave.plato.so/api/trpc)

Usage:
    from datagen_client import DatagenSession

    async with DatagenSession("espocrm") as session:
        await session.send_and_wait("Create a user named John Doe")
        artifact_id = await session.stop()

    # Multi-env end-to-end flow
    from datagen_client import DatagenEnvSpec
    envs = [
        DatagenEnvSpec(simulator="invoiceninja"),
        DatagenEnvSpec(simulator="dolibarr"),
    ]
    async with DatagenSession(envs=envs) as session:
        await session.send_and_wait("Create clients in invoiceninja and prospects in dolibarr")
        artifact_ids = await session.stop()

    # Restore from previous session artifacts (single env)
    async with DatagenSession("espocrm", artifact_id=artifact_id) as session:
        await session.send_and_wait("Verify previous data still exists")
        await session.stop()

    # Restore from previous session artifacts (multi env)
    restored_envs = [
        DatagenEnvSpec(simulator="invoiceninja", artifact_id=artifact_ids["invoiceninja"]),
        DatagenEnvSpec(simulator="dolibarr", artifact_id=artifact_ids["dolibarr"]),
    ]
    async with DatagenSession(envs=restored_envs) as session:
        await session.send_and_wait("Verify multi-env data still exists")
        await session.stop()

    # Fetch schema (full table metadata)
    async with DatagenSession("espocrm") as session:
        schema = await session.get_schema()
        env_schema = await session.get_schema(env_alias="espocrm")
        await session.stop()
"""

import asyncio
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


@dataclass
class DatagenConfig:
    """Configuration for the Datagen API client."""
    base_url: str
    api_key: str
    user_email: str
    plato_api_key: str
    user_name: Optional[str] = None
    org_id: Optional[int] = None

    @classmethod
    def from_env(cls) -> "DatagenConfig":
        """Create config from environment variables."""
        api_key = os.getenv("DATAGEN_API_KEY")
        user_email = os.getenv("DATAGEN_USER_EMAIL")
        plato_api_key = os.getenv("DATAGEN_PLATO_API_KEY")
        base_url = os.getenv("DATAGEN_BASE_URL", "https://cave.plato.so/api/trpc")

        if not api_key:
            raise ValueError("DATAGEN_API_KEY environment variable is required")
        if not user_email:
            raise ValueError("DATAGEN_USER_EMAIL environment variable is required")
        if not plato_api_key:
            raise ValueError("DATAGEN_PLATO_API_KEY environment variable is required")

        return cls(
            base_url=base_url,
            api_key=api_key,
            user_email=user_email,
            plato_api_key=plato_api_key,
            user_name=os.getenv("DATAGEN_USER_NAME"),
            org_id=int(os.getenv("DATAGEN_ORG_ID", "0")) if os.getenv("DATAGEN_ORG_ID") else None,
        )


@dataclass
class DatagenEnvSpec:
    """Multi-env configuration for datagen.init."""
    simulator: str
    artifact_id: Optional[str] = None
    dataset: str = "base"
    alias: Optional[str] = None
    has_images: Optional[bool] = None
    db_config_override: Optional[dict[str, Any]] = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "simulator": self.simulator,
            "artifact_id": self.artifact_id,
            "dataset": self.dataset,
        }
        if self.alias:
            payload["alias"] = self.alias
        if self.has_images is not None:
            payload["has_images"] = self.has_images
        if self.db_config_override:
            payload["db_config_override"] = self.db_config_override
        return payload


class DatagenClient:
    """Low-level async client for the Datagen tRPC API."""

    def __init__(self, config: DatagenConfig):
        self.base_url = config.base_url.rstrip('/')
        self.headers = {
            "Content-Type": "application/json",
            "X-API-Key": config.api_key,
            "X-User-Email": config.user_email,
            "X-Plato-Api-Key": config.plato_api_key,
        }
        if config.user_name:
            self.headers["X-User-Name"] = config.user_name
        if config.org_id is not None:
            self.headers["X-Org-Id"] = str(config.org_id)

        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "DatagenClient":
        """Async context manager entry."""
        # Long timeout needed for session init and polling (server can be slow with many events)
        self._client = httpx.AsyncClient(headers=self.headers, timeout=600.0)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        if self._client:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        """Get the HTTP client, creating one if needed."""
        if self._client is None:
            # Long timeout needed for session init and polling (server can be slow with many events)
            self._client = httpx.AsyncClient(headers=self.headers, timeout=600.0)
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _unwrap_trpc(self, data: Any) -> Any:
        """Normalize tRPC responses (batched or single)."""
        if isinstance(data, list):
            if not data:
                raise Exception("API Error: Empty batched response")
            data = data[0]

        if "error" in data:
            raise Exception(f"API Error: {data['error']['message']}")

        if "result" not in data:
            raise Exception("API Error: Missing result in response")

        return data["result"]["data"]["json"]

    async def _query(self, procedure: str, input_data: Optional[dict] = None) -> Any:
        """Call a tRPC query endpoint (GET)."""
        url = f"{self.base_url}/{procedure}"
        if input_data:
            # tRPC with superjson requires {"json": ...} wrapper for inputs
            wrapped_input = {"json": input_data}
            url += f"?input={quote(json.dumps(wrapped_input))}"

        resp = await self.client.get(url)
        resp.raise_for_status()

        return self._unwrap_trpc(resp.json())

    async def _mutation(self, procedure: str, input_data: dict) -> Any:
        """Call a tRPC mutation endpoint (POST)."""
        resp = await self.client.post(
            f"{self.base_url}/{procedure}?batch=1",
            json={"0": {"json": input_data}}
        )
        resp.raise_for_status()

        return self._unwrap_trpc(resp.json())

    # ==================== Simulator Endpoints ====================

    async def list_simulators(self) -> list:
        """Get list of available simulators."""
        return await self._query("simulator.list")

    async def get_simulator_versions(self, simulator_name: str) -> list:
        """Get available versions/artifacts for a simulator."""
        return await self._query("simulator.getVersions", {"simulatorName": simulator_name})

    async def get_db_config(self, artifact_id: str) -> list:
        """Get database configuration for an artifact."""
        return await self._query("simulator.getDbConfig", {"artifactId": artifact_id})

    # ==================== Session Endpoints ====================

    async def init_session(
        self,
        service: str,
        simulator_id: int,
        artifact_id: str,
        db_type: str,
        db_host: str,
        db_port: int,
        db_user: str,
        db_password: str,
        db_database: str,
        dataset: str = "base",
    ) -> dict:
        """Initialize a new datagen session."""
        return await self._mutation("datagen.init", {
            "service": service,
            "simulatorId": simulator_id,
            "artifact_id": artifact_id,
            "dataset": dataset,
            "db_type": db_type,
            "db_host": db_host,
            "db_port": db_port,
            "db_user": db_user,
            "db_password": db_password,
            "db_database": db_database,
        })

    async def init_session_multi(
        self,
        envs: Sequence[DatagenEnvSpec | dict[str, Any]],
        enable_checkpointing: bool = True,
        has_images: bool = False,
    ) -> dict:
        """Initialize a new multi-env datagen session."""
        payload_envs: list[dict[str, Any]] = []
        for env in envs:
            if isinstance(env, DatagenEnvSpec):
                payload_envs.append(env.to_payload())
            else:
                payload_envs.append(env)

        return await self._mutation("datagen.init", {
            "envs": payload_envs,
            "enableCheckpointing": enable_checkpointing,
            "has_images": has_images,
        })

    async def get_environment_status(self, session_id: str) -> dict:
        """Get the environment status for a session."""
        return await self._query("datagen.getEnvironmentStatus", {"sessionId": session_id})

    async def wait_for_environment_ready(
        self,
        session_id: str,
        timeout: int = 180,
        poll_interval: float = 3.0
    ) -> dict:
        """Wait for the environment to be ready."""
        elapsed = 0.0
        while elapsed < timeout:
            status = await self.get_environment_status(session_id)
            if status.get("status") == "ready":
                return status
            print(f"  Environment status: {status.get('status', 'unknown')}...")
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        raise TimeoutError(f"Environment not ready after {timeout} seconds")

    async def get_history(self, session_id: str) -> list:
        """Get conversation history for a session."""
        return await self._query("datagen.getHistory", {"sessionId": session_id})

    async def cleanup_session(self, session_id: str) -> dict:
        """Cleanup/end a session."""
        return await self._mutation("datagen.cleanup", {"sessionId": session_id})

    async def get_past_sessions(self, limit: int = 50) -> list:
        """Get list of past sessions."""
        return await self._query("datagen.getPastSessions", {"limit": limit})

    async def get_sessions_by_ids(self, session_ids: list[str]) -> list:
        """Get sessions by their IDs including finalArtifactId."""
        return await self._query("datagen.getSessionsByIds", {"sessionIds": session_ids})

    async def get_environment_mutations(self, session_id: str) -> list:
        """Get environment mutations for a session."""
        return await self._query("datagen.getEnvironmentMutations", {"sessionId": session_id})

    async def get_schema(self, session_id: str, env_alias: Optional[str] = None) -> dict:
        """Get the database schema for a session.

        Returns full JSON schemas for tables stored in datagen. For multi-env
        sessions, this includes per-env schemas unless env_alias is provided.
        """
        input_data: dict[str, Any] = {"sessionId": session_id}
        if env_alias:
            input_data["envAlias"] = env_alias
        return await self._query("datagen.getSchema", input_data)

    # ==================== Messaging Endpoints ====================

    async def send_message(self, session_id: str, message: str) -> dict:
        """Send a message to the agent (non-streaming)."""
        return await self._mutation("datagen.sendMessage", {
            "sessionId": session_id,
            "message": message,
        })

    async def get_message_events(
        self,
        session_id: str,
        after_event_id: Optional[int] = None
    ) -> dict:
        """Get message events for polling."""
        input_data = {"sessionId": session_id}
        if after_event_id is not None:
            input_data["afterEventId"] = after_event_id

        return await self._query("datagen.getMessageEvents", input_data)

    async def send_message_and_wait(
        self,
        session_id: str,
        message: str,
        timeout: int = 900,
        on_event: Optional[Callable[[dict], None]] = None,
        verbose: bool = True,
    ) -> list:
        """Send a message and wait for completion.

        Uses long-polling: server holds connection until events are ready.
        No client-side polling interval needed - server controls timing.
        """
        result = await self.send_message(session_id, message)
        run_id = result.get("runId", "unknown")
        print(f"  Started run: {run_id}")

        start_time = time.monotonic()
        last_event_id: Optional[int] = None
        all_events = []

        while True:
            elapsed = time.monotonic() - start_time
            remaining = timeout - elapsed

            if remaining <= 0:
                raise TimeoutError(f"Message not complete after {timeout} seconds")

            # Fetch events - server does long-polling (holds connection until events ready)
            try:
                result = await self.get_message_events(session_id, after_event_id=last_event_id)
            except Exception as poll_error:
                error_name = type(poll_error).__name__
                error_str = str(poll_error)
                # Retry on client timeouts AND server 504 gateway timeouts
                # Gateway often times out before backend responds - just retry quickly
                is_retryable = (
                    "Timeout" in error_name or
                    "504" in error_str or
                    "Gateway" in error_str or
                    "HTTPStatusError" in error_name
                )
                if is_retryable and remaining > 10:
                    # Short delay before retry - server is doing long-polling anyway
                    print(f"    [Retry] {error_name} - retrying in 2s "
                          f"(elapsed: {int(elapsed)}s, remaining: {int(remaining)}s)")
                    await asyncio.sleep(2)
                    continue
                raise  # Re-raise if not retryable or not enough time left

            is_running = result.get("isRunning", False)
            is_complete = result.get("isComplete", False)
            total_events = result.get("totalEventCount", 0)
            new_events = result.get("events", [])

            if verbose:
                print(f"    [Poll {int(elapsed)}s] running={is_running}, complete={is_complete}, "
                      f"total_events={total_events}, new_events={len(new_events)}")

            for event in new_events:
                all_events.append(event)
                event_id = event.get("eventId")
                if event_id is not None:
                    if last_event_id is None:
                        last_event_id = event_id
                    else:
                        last_event_id = max(last_event_id, event_id)

                if on_event:
                    on_event(event)

            if is_complete:
                if verbose:
                    print(f"    Execution complete after {int(elapsed)}s with {len(all_events)} events")
                return all_events

            # No sleep needed - server does long-polling, next request will block until events


# ==================== High-Level Session Manager ====================

class DatagenSession:
    """
    High-level session manager for datagen operations.

    Handles the full lifecycle: create session, send messages, stop and get artifact.

    Usage:
        # Start from latest version (single simulator)
        async with DatagenSession("espocrm") as session:
            events = await session.send_and_wait("Create test data...")
            artifact_id = await session.stop()

        # Start from a specific artifact (single simulator)
        async with DatagenSession("espocrm", artifact_id="abc123") as session:
            events = await session.send_and_wait("Create test data...")
            artifact_id = await session.stop()

        # Start with multiple simulators
        envs = [
            DatagenEnvSpec(simulator="invoiceninja"),
            DatagenEnvSpec(simulator="dolibarr"),
        ]
        async with DatagenSession(envs=envs) as session:
            await session.send_and_wait("Create test data for both sims")
            artifact_ids = await session.stop()

        # Restore from previous multi-env artifacts
        restored_envs = [
            DatagenEnvSpec(simulator="invoiceninja", artifact_id=artifact_ids["invoiceninja"]),
            DatagenEnvSpec(simulator="dolibarr", artifact_id=artifact_ids["dolibarr"]),
        ]
        async with DatagenSession(envs=restored_envs) as session:
            await session.send_and_wait("Verify data still exists")
            await session.stop()

        # Fetch schema (full table metadata)
        async with DatagenSession("espocrm") as session:
            schema = await session.get_schema()
            env_schema = await session.get_schema(env_alias="espocrm")
            await session.stop()
    """

    def __init__(
        self,
        simulator_name: Optional[str] = None,
        config: Optional[DatagenConfig] = None,
        on_event: Optional[Callable[[dict], None]] = None,
        artifact_id: Optional[str] = None,
        envs: Optional[Sequence[DatagenEnvSpec | dict[str, Any]]] = None,
        enable_checkpointing: bool = True,
        has_images: bool = False,
    ):
        if not simulator_name and not envs:
            raise ValueError("Provide simulator_name or envs")

        self.simulator_name = simulator_name
        self.config = config or DatagenConfig.from_env()
        self.on_event = on_event or self._default_event_handler
        self._initial_artifact_id = artifact_id
        self._envs = envs
        self._enable_checkpointing = enable_checkpointing
        self._has_images = has_images

        self._client: Optional[DatagenClient] = None
        self._session_id: Optional[str] = None
        self._simulator_id: Optional[int] = None
        self._artifact_id: Optional[str] = None
        self._artifact_ids: Optional[dict[str, str]] = None
        self._session_info: Optional[dict] = None

    @property
    def session_id(self) -> Optional[str]:
        """Get the current session ID."""
        return self._session_id

    @property
    def artifact_id(self) -> Optional[str]:
        """Get the artifact ID (available after stop())."""
        return self._artifact_id

    @property
    def artifact_ids(self) -> Optional[dict[str, str]]:
        """Get multi-env artifact IDs (available after stop())."""
        return self._artifact_ids
    @property
    def session_info(self) -> Optional[dict]:
        """Get the full session info dict."""
        return self._session_info

    async def __aenter__(self) -> "DatagenSession":
        """Create and initialize the session."""
        self._client = DatagenClient(self.config)
        await self._client.__aenter__()

        await self._create_session()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Cleanup the session."""
        if self._client:
            # Don't cleanup if we already stopped (to preserve artifact)
            if self._session_id and not self._artifact_id:
                try:
                    await self._client.cleanup_session(self._session_id)
                except Exception as e:
                    print(f"Warning: Failed to cleanup session: {e}")

            await self._client.__aexit__(exc_type, exc_val, exc_tb)

    async def _create_session(self) -> dict:
        """Create a new datagen session with full setup."""
        label = self.simulator_name or "multi-env session"
        print(f"Creating datagen session for {label}...")

        # Normalize envs
        if self._envs:
            env_specs: list[DatagenEnvSpec] = []
            for env in self._envs:
                if isinstance(env, DatagenEnvSpec):
                    env_specs.append(env)
                else:
                    env_specs.append(DatagenEnvSpec(**env))
        else:
            env_specs = [
                DatagenEnvSpec(
                    simulator=self.simulator_name or "",
                    artifact_id=self._initial_artifact_id,
                )
            ]

        # 1. Validate simulators
        print("  Listing simulators...")
        simulators = await self._client.list_simulators()
        simulator_lookup = {sim.get("name"): sim for sim in simulators}

        for env in env_specs:
            if env.simulator not in simulator_lookup:
                available = [s.get("name") for s in simulators]
                raise ValueError(
                    f"Simulator '{env.simulator}' not found. Available: {available}"
                )

        if self.simulator_name and self.simulator_name in simulator_lookup:
            self._simulator_id = simulator_lookup[self.simulator_name].get("id")

        # 2. Resolve artifacts for each env
        for env in env_specs:
            if env.artifact_id:
                print(f"  Using provided artifact for {env.simulator}: {env.artifact_id}")
                continue

            print(f"  Getting versions for {env.simulator}...")
            versions = await self._client.get_simulator_versions(env.simulator)
            if not versions:
                raise ValueError(
                    f"No versions available for simulator '{env.simulator}'"
                )

            env.artifact_id = versions[0]["artifactId"]
            print(f"  Using latest artifact for {env.simulator}: {env.artifact_id}")

        # 3. Initialize session (multi-env API)
        print("  Initializing session...")
        session = await self._client.init_session_multi(
            envs=env_specs,
            enable_checkpointing=self._enable_checkpointing,
            has_images=self._has_images,
        )

        self._session_id = session["sessionId"]
        self._session_info = session
        print(f"  Session created: {self._session_id}")

        # 4. Wait for environment
        print("  Waiting for environment to be ready...")
        await self._client.wait_for_environment_ready(self._session_id)
        print("  Environment ready!")

        return session

    async def send_and_wait(
        self,
        message: str,
        timeout: int = 900,
    ) -> list:
        """
        Send a message and wait for completion.

        Args:
            message: The message to send to the datagen agent
            timeout: Maximum seconds to wait (server does long-polling)

        Returns:
            List of all events from the message processing
        """
        if not self._client or not self._session_id:
            raise RuntimeError("Session not initialized. Use 'async with' context manager.")

        print(f"  Sending message ({len(message)} chars)...")
        return await self._client.send_message_and_wait(
            self._session_id,
            message,
            timeout=timeout,
            on_event=self.on_event,
        )

    async def stop(
        self,
        max_retries: int = 30,
        retry_delay: float = 5.0,
    ) -> str | dict[str, str]:
        """
        Stop the session and get the final artifact ID(s).

        Polls for the finalArtifactId with retries since the webhook that sets
        it may not have completed by the time cleanup returns.

        Args:
            max_retries: Maximum number of polling attempts (default: 10)
            retry_delay: Seconds to wait between retries (default: 2.0)

        Returns:
            For single-env sessions, the artifact_id for the generated data.
            For multi-env sessions, a map of alias -> artifact_id.

        Raises:
            RuntimeError: If session not initialized or artifact_id not available after retries
        """
        if not self._client or not self._session_id:
            raise RuntimeError("Session not initialized.")

        print("  Stopping session...")
        await self._client.cleanup_session(self._session_id)

        # Poll for final artifacts with retries (webhook may not have completed yet)
        print("  Fetching final artifact ID(s)...")
        for attempt in range(1, max_retries + 1):
            past_sessions = await self._client.get_past_sessions(limit=200)
            if isinstance(past_sessions, dict):
                sessions = past_sessions.get("sessions", [])
            else:
                sessions = past_sessions
            session_data = next(
                (s for s in sessions if s.get("sessionId") == self._session_id),
                None,
            )

            if session_data:
                final_ids = session_data.get("finalArtifactIds") or {}
                final_id = session_data.get("finalArtifactId")

                if final_ids:
                    self._artifact_ids = final_ids
                    if len(final_ids) == 1:
                        self._artifact_id = next(iter(final_ids.values()))
                    break

                if final_id:
                    self._artifact_id = final_id
                    break

                if attempt == 1:
                    print(f"    DEBUG: Session keys: {list(session_data.keys())}")
                    print(
                        "    DEBUG: "
                        f"finalArtifactId={session_data.get('finalArtifactId')}, "
                        f"finalArtifactIds={session_data.get('finalArtifactIds')}"
                    )

            if attempt < max_retries:
                print(f"    Artifact ID not ready, retrying ({attempt}/{max_retries})...")
                await asyncio.sleep(retry_delay)

        # Fallback to session_info for single-env sessions
        if not self._artifact_id and self._session_info:
            self._artifact_id = self._session_info.get("artifactId")

        if not self._artifact_id and not self._artifact_ids:
            raise RuntimeError(
                f"Failed to get artifact ID for session {self._session_id} after {max_retries} retries. "
                f"The webhook may have failed or the session did not produce an artifact."
            )

        if self._artifact_ids and len(self._artifact_ids) > 1:
            print(f"  Session stopped. Artifact IDs: {self._artifact_ids}")
            return self._artifact_ids

        print(f"  Session stopped. Artifact ID: {self._artifact_id}")
        return self._artifact_id

    async def get_history(self) -> list:
        """Get the conversation history for this session."""
        if not self._client or not self._session_id:
            raise RuntimeError("Session not initialized.")
        return await self._client.get_history(self._session_id)

    async def get_environment_mutations(self) -> list:
        """Get the environment mutations for this session."""
        if not self._client or not self._session_id:
            raise RuntimeError("Session not initialized.")
        return await self._client.get_environment_mutations(self._session_id)

    async def get_schema(self, env_alias: Optional[str] = None) -> dict:
        """Get the database schema for this session.

        Returns full JSON schemas for tables stored in datagen.
        """
        if not self._client or not self._session_id:
            raise RuntimeError("Session not initialized.")
        return await self._client.get_schema(self._session_id, env_alias=env_alias)

    @staticmethod
    def _default_event_handler(event: dict) -> None:
        """Default event handler - prints key events."""
        event_type = event.get("eventType") or event.get("type") or "unknown"
        content = event.get("content", "")

        if event_type == "text":
            # Truncate long responses
            if len(content) > 200:
                content = content[:200] + "..."
            print(f"    Agent: {content}")
        elif event_type == "tool_call":
            tool_data = event.get("data") or event.get("toolData") or {}
            tool = tool_data.get("tool", "unknown")
            print(f"    Tool: {tool}")
        elif event_type == "message_done":
            print("    --- Message complete ---")


# ==================== Utility Functions ====================

def format_data_generation_message(
    data_description: str,
    required_data: list[dict],
    task_name: str = "",
) -> str:
    """
    Format a data generation request message.

    Args:
        data_description: Human-readable description of the data context
        required_data: List of entity specifications with fields/links
        task_name: Optional task name for reference

    Returns:
        Formatted message string for the datagen agent
    """
    lines = ["Please create the following test data for the CRM:"]

    if task_name:
        lines.append(f"\n## Task: {task_name}")

    lines.append(f"\n## Context\n{data_description}")

    lines.append("\n## Required Records")
    lines.append("Create these records with the exact field values and links specified:\n")
    lines.append("```json")
    lines.append(json.dumps(required_data, indent=2))
    lines.append("```")

    lines.append("\nIMPORTANT:")
    lines.append("- Create ALL records listed above")
    lines.append("- Use the exact field values specified")
    lines.append("- Establish all links/relationships as specified")
    lines.append("- For 'notes' fields, create actual Note records attached to the entity")

    return "\n".join(lines)


# ==================== CLI Test ====================

async def _test_connection():
    """Test the datagen connection."""
    print("Testing Datagen API connection...")

    config = DatagenConfig.from_env()
    print(f"  Base URL: {config.base_url}")
    print(f"  User: {config.user_email}")

    async with DatagenClient(config) as client:
        print("\nListing simulators...")
        simulators = await client.list_simulators()
        print(f"  Found {len(simulators)} simulators:")
        for sim in simulators[:5]:
            print(f"    - {sim.get('name')} (ID: {sim.get('id')})")

        if simulators:
            sim_name = simulators[0].get("name")
            print(f"\nGetting versions for '{sim_name}'...")
            versions = await client.get_simulator_versions(sim_name)
            print(f"  Found {len(versions)} versions")
            if versions:
                print(f"  Latest: {versions[0].get('artifactId')}")

    print("\nConnection test successful!")


if __name__ == "__main__":
    asyncio.run(_test_connection())

