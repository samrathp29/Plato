# Plato Project February 2026

## About Plato

**Plato** is a platform for training, testing, and benchmarking AI agents in interactive environments—specifically browser-based settings where tasks involve interacting with realistic web apps.

This is the framework used by [plato.so](https://plato.so). 

---

### 🧠 1. Managed Browser Environments

Plato provides **sandboxed web applications** (e.g., CRMs, collaboration tools) that you can snapshot and restart. Agents interact with these environments just like a human user—clicking, reading screens, and filling forms—but executed programmatically.

### 🔄 2. Snapshots (Artifacts)

You can capture an environment in a specific state (e.g., with specific data already populated) and run multiple agents against that exact starting point for evaluation. In your project, these snapshots are referred to as **Artifacts**.

### 🚀 3. Model Execution via Chronos

You launch agent sessions using the **Chronos API**. When triggering a session, you specify:

* **World Configuration:** Which artifacts to load.
* **Prompt/Instruction:** What the agent needs to achieve.
* **Model:** Which LLM to run (e.g., Claude).

Chronos executes the agent within the environment and returns the logs for your **verifier** to judge.

### 📋 4. Verification

The project emphasizes **automated verification**. Every task must have a clear ground truth and an unambiguous check that can be coded to determine success or failure without manual oversight.

### 📈 5. Benchmarking

By measuring performance across multiple runs, you can compute metrics like **pass@k**. This helps identify the limits of frontier models and determines exactly where they succeed or fail.

---

> **The Bottom Line:**
> Plato allows you to create realistic interactive tasks, run AI agents inside those environments, and verify their solutions in a reproducible, automated way.

# Objective

Create challenging verifiable tasks using Plato environments

**Evaluation criteria**

- Scalability - How scalable is this (even if it requires peoples)
- Difficulty - Do frontier models struggle to solve these tasks (i.e pass@8 < 100%)
- Realistic - Do the tasks correspond to things people may actually use it for (economic value)
- Objective - The correctness of the task should be indisputable and not tied to preference (unless the preferences are included in the task)
- Unambiguous - The task should not have multiple correct answers/outcomes (unless it can be guaranteed that the verifiers will account for all possible solutions)
- Diversity - How easily the tasks generated using your approach cover a wide breadth of skills/functionality of the environment

# Guidelines

We have tools set up to:

- run environments
- insert synthetic data into environments
- snapshot environment states (to resume agents/sims from that state)
- benchmark models

### Ideas/Guidance

It is important to generate tasks that don’t require solving them to create the verifier. Or at least where there can be a way to solve it more easily than actually solving it by using a browser and clicking around with no extra knowledge. Some examples of this could be:

- generating the task first and then the data. examples:
    - “What was the highest value transaction of 2026” → Generate data for transactions taking note of which one has the highest value
    - “What is the name of the last meeting that of the user who led the Plato Enterprise deal” → Generate a user with a bunch of meetings, generate a deal called “Plato Enterprise deal” tied to that user
- backtracking/abstracting from a simple task. example:
    - “In the crm, what is the address of the person named Rob Farlow” → “in the crm, what is the email of the person referenced in the December 20th meeting with the Stark industries account” → “in the crm, what is the email of the person referenced in the the December 20th meeting with the highest value account”
    - Using this method you can add complexity layer by layer where the LLM should be able to solve each layer individually but unable to solve it if strung together in one task. This also allows easily scaling up the layers of abstraction to determine where the models start to fail
- starting with a task the model is able to solve and introducing errors/complexity/distractions. example:


## Creating snapshots

```python
  envs = [
    DatagenEnvSpec(simulator="espocrm", artifact_id="56f85a14-8e82-4053-a7df-8490c31a14e3"),
    DatagenEnvSpec(simulator="mattermost", artifact_id="1b642f11-10a5-44cd-8b3f-cd5dbe7108de"),
  ]

  async with DatagenSession(envs=envs) as session:
    events = await session.send_and_wait("Give me a json object containing the schema of all the tables in the espocrm database", timeout=120)
    schema = extract_json_from_datagen_response(events)
    print(f"Schema: {schema}")

    await session.send_and_wait("Create a user named John Doe in the espocrm database and a user on mattermost with the same name/email", timeout=120)

    artifact_id = await session.stop()
    print(f"Artifact ID: {artifact_id}")
```

Artifacts are snapshots of the website. using `session.stop()` will snapshot the website in the current state which can later be resumed as seen below:

## Running agents

```python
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
          "image": "computer-use:latest",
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
```

```python
await run_chonos_session("Give me a json list in the format of [{\"name\": \"<name>\", \"email\": \"<email>\", \"mattermostUsername\": \"<mattermostUsername>\"}] of all the users in the espocrm and their associated mattermost usernames")
```

# Deliverables

The ideal output is a list of tasks and verifiers (as defined at the top).

![image.png](attachment:ee6fdb6c-2de3-497c-b5c7-f7ee1bd84aea:image.png)

It is also useful to provide a pass@N rate for the tasks to see something like this.

# Final Notes

This is a very open ended project. You do not have to follow any of the listed ideas/guidelines. The ultimate goal is to synthetically create challenging tasks.