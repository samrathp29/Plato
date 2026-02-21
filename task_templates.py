"""Task Template Engine for Plato Benchmark.

Defines task templates, instances, verification functions, and the registry
for generating scalable benchmark tasks.
"""

from __future__ import annotations

import json
import random
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any

from datagen_client import format_data_generation_message

# ===================== Name Pools =====================

COMPANY_PREFIXES = [
    "Stellar", "Apex", "Quantum", "Nova", "Summit", "Vertex", "Nexus", "Prime",
    "Horizon", "Catalyst", "Pinnacle", "Zenith", "Vanguard", "Atlas", "Beacon",
    "Crest", "Dynamo", "Echo", "Forge", "Granite", "Ionic", "Jasper", "Kinetic",
    "Lumen", "Meridian", "Onyx", "Prism", "Quartz", "Radiant", "Synapse",
]

COMPANY_SUFFIXES = [
    "Industries", "Solutions", "Corp", "Global", "Tech", "Systems", "Dynamics",
    "Labs", "Group", "Enterprises", "Holdings", "Partners", "Ventures", "Digital",
    "Analytics",
]

DEAL_NAMES = [
    "Enterprise Platform Upgrade", "Cloud Migration Project", "Data Analytics Suite",
    "Premium Support Contract", "Security Compliance Audit", "API Integration Bundle",
    "Digital Transformation Initiative", "Infrastructure Modernization",
    "AI Automation Pilot", "Customer Portal Development", "ERP System Deployment",
    "Mobile App Rollout", "Network Optimization Project", "Disaster Recovery Setup",
    "DevOps Pipeline Implementation", "Business Intelligence Dashboard",
    "CRM Customization Package", "Managed Services Agreement",
    "Training & Onboarding Program", "Annual License Renewal",
    "Consulting Engagement", "Performance Tuning Project",
    "Compliance Framework Setup", "Workflow Automation Suite",
    "Edge Computing Deployment", "Database Migration Service",
    "Identity Management System", "Content Delivery Network",
    "Load Balancing Solution", "Monitoring & Alerting Platform",
    "Virtualization Platform", "Data Warehouse Setup", "Cybersecurity Assessment",
    "IoT Gateway Deployment", "Blockchain Integration", "Chatbot Implementation",
    "Video Conferencing Setup", "SaaS Migration Project",
    "Supply Chain Optimization", "HR Management System",
    "Accounting Software Upgrade", "Marketing Automation Platform",
    "Customer Feedback System", "Inventory Management Solution",
    "Payment Processing Integration", "Document Management System",
    "Project Management Tool", "Quality Assurance Framework",
    "Backup & Recovery Service", "Unified Communications Setup",
]

OPPORTUNITY_STAGES = [
    "Prospecting", "Qualification", "Needs Analysis", "Value Proposition",
    "Proposal/Price Quote", "Negotiation/Review", "Closed Won", "Closed Lost",
]

FIRST_NAMES = [
    "James", "Maria", "Robert", "Sarah", "David", "Emma", "Michael", "Lisa",
    "John", "Anna", "William", "Jennifer", "Richard", "Patricia", "Thomas",
    "Linda", "Charles", "Barbara", "Daniel", "Susan", "Matthew", "Dorothy",
    "Anthony", "Karen", "Steven", "Nancy", "Andrew", "Betty", "Paul", "Helen",
]

LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Anderson", "Taylor", "Thomas", "Moore",
    "Jackson", "Martin", "Lee", "Thompson", "White", "Harris", "Clark",
    "Lewis", "Robinson", "Walker", "Young", "Allen", "King", "Wright", "Scott",
    "Hill",
]

MEETING_SUBJECTS = [
    "Q1 Strategy Review", "Product Roadmap Discussion", "Budget Planning Session",
    "Client Onboarding Kickoff", "Technical Architecture Review",
    "Sales Pipeline Review", "Partnership Exploration", "Quarterly Business Review",
    "Sprint Retrospective", "Customer Success Check-in",
    "Contract Renewal Discussion", "Feature Prioritization",
    "Incident Post-Mortem", "Compliance Review Meeting", "Team Standup",
    "Executive Briefing", "Vendor Evaluation", "Risk Assessment Workshop",
    "Innovation Brainstorm", "Stakeholder Alignment",
]

EMAIL_DOMAINS = [
    "techcorp.com", "globalinc.net", "innovate.io", "nexusgroup.com",
    "primesystems.org", "futuretech.co", "dataworks.com", "cloudnine.io",
]


# ===================== Data Models =====================

class DifficultyLevel(Enum):
    EASY = 1       # direct entity lookup (0 hops)
    MEDIUM = 2     # 1 join / 1 indirection
    HARD = 3       # 2-3 joins + filtering
    EXPERT = 4     # 4+ hops, cross-app, distractors


@dataclass
class TaskInstance:
    task_id: str
    template_id: str
    difficulty: DifficultyLevel
    simulators: list[str]
    prompt: str
    expected_answer: Any
    answer_format: str
    datagen_commands: list[str]
    artifact_ids: dict[str, str]
    verification_type: str
    verification_config: dict[str, Any]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "template_id": self.template_id,
            "difficulty": self.difficulty.value,
            "difficulty_name": self.difficulty.name,
            "simulators": self.simulators,
            "prompt": self.prompt,
            "expected_answer": self.expected_answer,
            "answer_format": self.answer_format,
            "datagen_commands": self.datagen_commands,
            "artifact_ids": self.artifact_ids,
            "verification_type": self.verification_type,
            "verification_config": self.verification_config,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskInstance:
        return cls(
            task_id=data["task_id"],
            template_id=data["template_id"],
            difficulty=DifficultyLevel(data["difficulty"]),
            simulators=data["simulators"],
            prompt=data["prompt"],
            expected_answer=data["expected_answer"],
            answer_format=data["answer_format"],
            datagen_commands=data["datagen_commands"],
            artifact_ids=data.get("artifact_ids", {}),
            verification_type=data["verification_type"],
            verification_config=data.get("verification_config", {}),
            metadata=data.get("metadata", {}),
        )


# ===================== Verification =====================

def _normalize_string(s: str) -> str:
    """Normalize a string for comparison."""
    return re.sub(r'\s+', ' ', s.strip().lower())


def _extract_answer_text(output: str) -> str:
    """Strip common wrapper patterns from agent output."""
    if not output:
        return ""
    text = re.sub(r'[*_`]+', '', output)  # markdown
    text = re.sub(r'[$€£¥,]', '', text)   # currency/commas
    text = text.strip().strip('"\'').strip()
    return text


def verify_exact(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None:
        return False
    case_sensitive = config.get("case_sensitive", False)
    answer = _extract_answer_text(output)
    expected_str = str(expected).strip()

    if case_sensitive:
        return answer == expected_str

    norm_answer = _normalize_string(answer)
    norm_expected = _normalize_string(expected_str)

    if norm_answer == norm_expected:
        return True
    # Lenient: expected is a substring and output isn't excessively long
    if norm_expected in norm_answer and len(norm_answer) < len(norm_expected) * 3:
        return True
    # Last-line fallback: agent may include reasoning before the final answer
    last_line = _extract_answer_text(output.strip().split('\n')[-1])
    if _normalize_string(last_line) == norm_expected:
        return True
    return False


def verify_numeric_tolerance(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None:
        return False
    tolerance = config.get("tolerance", 0.01)
    answer = _extract_answer_text(output)
    try:
        output_num = float(re.sub(r'[^0-9.\-]', '', answer))
        expected_num = float(expected)
        if expected_num == 0:
            return abs(output_num) <= tolerance
        return abs(output_num - expected_num) / abs(expected_num) <= tolerance
    except (ValueError, TypeError):
        return False


def verify_set_equals(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None:
        return False
    case_sensitive = config.get("case_sensitive", False)
    try:
        output_list = json.loads(output)
        if not isinstance(output_list, list):
            return False
    except json.JSONDecodeError:
        output_list = [s.strip() for s in output.split(',')]

    expected_list = expected if isinstance(expected, list) else [expected]

    if case_sensitive:
        return set(str(x).strip() for x in output_list) == set(str(x).strip() for x in expected_list)
    return (set(_normalize_string(str(x)) for x in output_list) ==
            set(_normalize_string(str(x)) for x in expected_list))


def verify_contains_all(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None or not isinstance(expected, dict):
        return False
    case_sensitive = config.get("case_sensitive", False)
    try:
        output_data = json.loads(output)
        if not isinstance(output_data, dict):
            return False
    except json.JSONDecodeError:
        return False

    for key, value in expected.items():
        if key not in output_data:
            return False
        if case_sensitive:
            if str(output_data[key]).strip() != str(value).strip():
                return False
        else:
            if _normalize_string(str(output_data[key])) != _normalize_string(str(value)):
                return False
    return True


def verify_json_field(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None:
        return False
    field_path = config.get("field_path", "")
    case_sensitive = config.get("case_sensitive", False)
    try:
        data = json.loads(output)
        for key in field_path.split('.'):
            if isinstance(data, dict):
                data = data[key]
            elif isinstance(data, list):
                data = data[int(key)]
            else:
                return False
        if case_sensitive:
            return str(data).strip() == str(expected).strip()
        return _normalize_string(str(data)) == _normalize_string(str(expected))
    except (json.JSONDecodeError, KeyError, IndexError, ValueError, TypeError):
        return False


VERIFIERS = {
    "exact": verify_exact,
    "numeric_tolerance": verify_numeric_tolerance,
    "set_equals": verify_set_equals,
    "contains_all": verify_contains_all,
    "json_field": verify_json_field,
}


def verify_task(task: TaskInstance, agent_output: str | None) -> bool:
    verifier = VERIFIERS.get(task.verification_type)
    if not verifier:
        raise ValueError(f"Unknown verification type: {task.verification_type}")
    return verifier(agent_output, task.expected_answer, task.verification_config)


# ===================== Template Base Class =====================

class TaskTemplate(ABC):
    template_id: str
    simulators: list[str]
    skill_tags: list[str]

    @abstractmethod
    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        ...

    @abstractmethod
    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        ...

    @abstractmethod
    def extract_answer(self, params: dict[str, Any]) -> Any:
        ...

    @abstractmethod
    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        ...

    def get_answer_format(self) -> str:
        return "string"

    def get_verification_type(self) -> str:
        return "exact"

    def get_verification_config(self) -> dict[str, Any]:
        return {"case_sensitive": False}


# ===================== Concrete Templates =====================

class HighestValueOpportunityTemplate(TaskTemplate):
    template_id = "espocrm_highest_value_opportunity"
    simulators = ["espocrm"]
    skill_tags = ["aggregation", "filtering", "navigation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_accounts = 1 + difficulty.value  # 2..5
        target_num_opps = 3 + difficulty.value * 2  # 5..11

        # Unique account names
        prefixes = rng.sample(COMPANY_PREFIXES, num_accounts)
        accounts = [f"{p} {rng.choice(COMPANY_SUFFIXES)}" for p in prefixes]
        target_account = accounts[0]

        # Opportunities per account
        all_opps: list[dict[str, Any]] = []
        deal_pool = list(DEAL_NAMES)
        rng.shuffle(deal_pool)
        deal_iter = iter(deal_pool)

        for i, account in enumerate(accounts):
            n_opps = target_num_opps if i == 0 else rng.randint(2, max(2, target_num_opps - 2))
            for _ in range(n_opps):
                deal = next(deal_iter, f"Custom Deal {len(all_opps) + 1}")
                all_opps.append({
                    "name": f"{account} - {deal}",
                    "account": account,
                    "stage": rng.choice(OPPORTUNITY_STAGES),
                })

        # Unique amounts; use high range to overshadow pre-existing data in base artifact
        amounts = rng.sample(range(2_000_000, 50_000_000, 5000), len(all_opps))
        max_val = max(amounts)
        max_idx = amounts.index(max_val)

        target_indices = [i for i, o in enumerate(all_opps) if o["account"] == target_account]
        swap_idx = rng.choice(target_indices)
        amounts[max_idx], amounts[swap_idx] = amounts[swap_idx], amounts[max_idx]

        for i, opp in enumerate(all_opps):
            opp["amount"] = amounts[i]

        # Ensure target account has highest total (needed for EXPERT)
        account_totals: dict[str, int] = {}
        for opp in all_opps:
            account_totals[opp["account"]] = account_totals.get(opp["account"], 0) + opp["amount"]

        other_max = max((v for k, v in account_totals.items() if k != target_account), default=0)
        if account_totals[target_account] <= other_max:
            deficit = other_max - account_totals[target_account] + 5000
            boost_candidates = [i for i in target_indices if i != swap_idx]
            if boost_candidates:
                all_opps[rng.choice(boost_candidates)]["amount"] += deficit

        return {
            "accounts": [{"name": a} for a in accounts],
            "opportunities": all_opps,
            "target_opportunity_name": all_opps[swap_idx]["name"],
            "target_amount": all_opps[swap_idx]["amount"],
            "target_account": target_account,
        }

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        # First: clear pre-existing opportunities so only our seeded data exists
        clear_cmd = (
            "Delete ALL existing Opportunity records from the EspoCRM database. "
            "Make sure no Opportunity records remain after this operation."
        )

        required_data: list[dict[str, Any]] = []
        for account in params["accounts"]:
            required_data.append({
                "entity_type": "Account",
                "name": account["name"],
            })
        for opp in params["opportunities"]:
            required_data.append({
                "entity_type": "Opportunity",
                "name": opp["name"],
                "amount": opp["amount"],
                "stage": opp["stage"],
                "link_to_account": opp["account"],
            })

        create_cmd = format_data_generation_message(
            data_description=(
                "Create accounts and opportunities in EspoCRM. "
                "Each opportunity must be linked to its specified account. "
                "Use the exact names and amounts provided."
            ),
            required_data=required_data,
            task_name="Highest Value Opportunity",
        )

        return [clear_cmd, create_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["target_opportunity_name"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "

        if difficulty == DifficultyLevel.EASY:
            return (
                f"{base}"
                "What is the name of the opportunity with the highest amount? "
                "Return ONLY the opportunity name as plain text, nothing else."
            )
        elif difficulty == DifficultyLevel.MEDIUM:
            return (
                f"{base}"
                f"Look at the opportunities for the account \"{params['target_account']}\". "
                "Which opportunity has the highest amount? "
                "Return ONLY the opportunity name as plain text, nothing else."
            )
        elif difficulty == DifficultyLevel.HARD:
            return (
                f"{base}"
                "Find the account that has the most opportunities associated with it. "
                "Among that account's opportunities, which one has the highest amount? "
                "Return ONLY the opportunity name as plain text, nothing else."
            )
        else:  # EXPERT
            return (
                f"{base}"
                "Among all accounts that have at least 3 opportunities, "
                "find the account whose total opportunity value (sum of all opportunity amounts) is the highest. "
                "Then identify the single opportunity with the highest individual amount for that account. "
                "Return ONLY that opportunity name as plain text, nothing else."
            )


# ===================== Registry & Generation =====================

TEMPLATE_REGISTRY: dict[str, TaskTemplate] = {}


def _register(template: TaskTemplate) -> None:
    TEMPLATE_REGISTRY[template.template_id] = template


_register(HighestValueOpportunityTemplate())


def instantiate_task(
    template: TaskTemplate,
    difficulty: DifficultyLevel,
    seed: int,
) -> TaskInstance:
    rng = random.Random(seed)
    params = template.generate_params(rng, difficulty)

    return TaskInstance(
        task_id=f"{template.template_id}_{difficulty.name.lower()}_{seed:06d}",
        template_id=template.template_id,
        difficulty=difficulty,
        simulators=list(template.simulators),
        prompt=template.build_prompt(params, difficulty),
        expected_answer=template.extract_answer(params),
        answer_format=template.get_answer_format(),
        datagen_commands=template.build_datagen_commands(params),
        artifact_ids={},
        verification_type=template.get_verification_type(),
        verification_config=template.get_verification_config(),
        metadata={"seed": seed, "params": params},
    )


def generate_task_batch(
    count: int,
    difficulty: DifficultyLevel | None = None,
    template_ids: list[str] | None = None,
    seed_start: int = 0,
) -> list[TaskInstance]:
    templates = list(TEMPLATE_REGISTRY.values())
    if template_ids:
        templates = [TEMPLATE_REGISTRY[tid] for tid in template_ids if tid in TEMPLATE_REGISTRY]
    if not templates:
        raise ValueError("No templates available")

    difficulties = [difficulty] if difficulty else list(DifficultyLevel)

    tasks = []
    for i in range(count):
        tmpl = templates[i % len(templates)]
        diff = difficulties[i % len(difficulties)]
        task = instantiate_task(tmpl, diff, seed_start + i)
        tasks.append(task)

    return tasks
