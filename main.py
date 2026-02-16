import os
from plato.v2 import AsyncPlato, Env
from dotenv import load_dotenv
import asyncio
from datagen_client import DatagenSession, DatagenEnvSpec
from helpers import extract_json_from_datagen_response
from plato.v2.async_ import AsyncChronos

load_dotenv(dotenv_path=".env")

PLATO_API_KEY = os.getenv("PLATO_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

async def main():
    client = AsyncPlato(api_key=PLATO_API_KEY)
    session = await client.sessions.create(envs=[
      Env.artifact(artifact_id="56f85a14-8e82-4053-a7df-8490c31a14e3", alias="espocrm"),
      Env.artifact(artifact_id="1b642f11-10a5-44cd-8b3f-cd5dbe7108de", alias="mattermost"),
      Env.artifact(artifact_id="0b950a5a-1f75-4665-a6a0-515698abf64c", alias="metabase"),
      Env.artifact(artifact_id="2b5d3b78-fd7d-4e48-a346-0638c5f23fef", alias="opencart"),
    ])

    await session.wait_until_ready()

    snapshot_response = await session.snapshot()
    snapshot_results = snapshot_response.results

    for job_id in snapshot_results.keys():
        result = snapshot_results[job_id]
        print(f"Artifact ID: {result.artifact_id}")

    await session.close()
    await client.close()


async def run_datagen_session():
    """
    Datagensessions are an agent API that is connected to the database.
    You can use it to understand the structure of the database or to create data in the database.

    Calling stop will snapshot the enviornment and return the artifact id.

    The artifact_id can be used to spin up instances from that starting point.
    """

    envs = [
      DatagenEnvSpec(simulator="espocrm", artifact_id="56f85a14-8e82-4053-a7df-8490c31a14e3"),
      DatagenEnvSpec(simulator="mattermost", artifact_id="1b642f11-10a5-44cd-8b3f-cd5dbe7108de"),
    ]

    async with DatagenSession(envs=envs) as session:
      schemas = await session.get_schema()
      print(f"Schemas: {schemas}")

      await session.send_and_wait("Create a user named John Doe in the espocrm database and a user on mattermost with the same name/email", timeout=900)

      # get output
      events = await session.send_and_wait("List all the users in the espocrm database")
      output = extract_json_from_datagen_response(events)
      print(f"Output: {output}")


      artifact_id = await session.stop()
      print(f"Artifact ID: {artifact_id}")


async def run_chonos_session(prompt: str):
  async with AsyncChronos(api_key=PLATO_API_KEY) as chronos:
    session = await chronos.launch(
      world_package="plato-world-cua-benchmark",
      world_config={
        "envs": [
          {
            "type": "artifact",
            "artifact_id": "56f85a14-8e82-4053-a7df-8490c31a14e3",
            "alias": "espocrm"
          },
          {
            "type": "artifact",
            "artifact_id": "1b642f11-10a5-44cd-8b3f-cd5dbe7108de",
            "alias": "mattermost"
          },
        ],
        "instruction": prompt,
        "agent": {
          "package": "computer-use:latest",
          "config": {
            "model_name": "anthropic/claude-sonnet-4-5",
            "use_extension_recorder": False,
            "anthropic_api_key": ANTHROPIC_API_KEY,
          }
        },
        "login_flow": True,
        "plato_api_key": PLATO_API_KEY,
        "max_turns": 100,
      }
    )

    await session.wait_until_complete()

    logs = await session.get_logs()

    chat_logs = [
        log for log in logs.logs
        if log.attributes and log.attributes.get('gen_ai.operation.name') == 'chat'
    ]
    last_chat_message = chat_logs[-1] if chat_logs else None

    # this is where you can extract json from the output and compare to the expected answer

    print(f"Last chat message: {last_chat_message.attributes.get('gen_ai.output.messages')}")


    await session.close()
    await chronos.close()


if __name__ == "__main__":
    # asyncio.run(run_chonos_session("Give me a json list in the format of [{\"name\": \"<name>\", \"email\": \"<email>\", \"mattermostUsername\": \"<mattermostUsername>\"}] of all the users in the espocrm and their associated mattermost usernames"))
    asyncio.run(run_datagen_session())
