import os
from plato.v2 import AsyncPlato, Env
from dotenv import load_dotenv
import asyncio


load_dotenv(dotenv_path=".env")

PLATO_API_KEY = os.getenv("PLATO_API_KEY")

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


async def run_chonos_session():
  pass


if __name__ == "__main__":
    asyncio.run(main())
