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


def _extract_last_line_text(output: str) -> str:
    """Extract and clean the last non-empty line from agent output."""
    if not output:
        return ""
    lines = [l.strip() for l in output.strip().split('\n') if l.strip()]
    if not lines:
        return ""
    return _extract_answer_text(lines[-1])


def _extract_json_from_output(output: str, expected_type: type = None):
    """Try to extract a JSON value from verbose agent output.

    Attempts in order:
    1. json.loads on the full output
    2. Extract from ```json ... ``` code blocks
    3. Find [...] or {...} patterns in the text
    4. Try the last non-empty line
    Returns parsed JSON or None.
    """
    if not output:
        return None

    # 1. Direct parse
    try:
        parsed = json.loads(output.strip())
        if expected_type is None or isinstance(parsed, expected_type):
            return parsed
    except (json.JSONDecodeError, ValueError):
        pass

    # 2. Code block extraction (```json ... ``` or ``` ... ```)
    code_block_patterns = [
        r'```json\s*([\s\S]*?)```',
        r'```\s*([\s\S]*?)```',
    ]
    for pattern in code_block_patterns:
        matches = re.findall(pattern, output)
        for match in reversed(matches):  # prefer last code block
            try:
                parsed = json.loads(match.strip())
                if expected_type is None or isinstance(parsed, expected_type):
                    return parsed
            except (json.JSONDecodeError, ValueError):
                continue

    # 3. Find JSON array [...] or object {...} in text
    if expected_type is list or expected_type is None:
        array_matches = re.findall(r'\[[\s\S]*?\]', output)
        for match in reversed(array_matches):
            try:
                parsed = json.loads(match)
                if isinstance(parsed, list):
                    return parsed
            except (json.JSONDecodeError, ValueError):
                continue

    if expected_type is dict or expected_type is None:
        obj_matches = re.findall(r'\{[\s\S]*?\}', output)
        for match in reversed(obj_matches):
            try:
                parsed = json.loads(match)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, ValueError):
                continue

    # 4. Try last line
    last_line = _extract_last_line_text(output)
    if last_line:
        try:
            parsed = json.loads(last_line)
            if expected_type is None or isinstance(parsed, expected_type):
                return parsed
        except (json.JSONDecodeError, ValueError):
            pass

    return None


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

    def _check_num(text: str) -> bool | None:
        """Try to parse a number from text and compare. Returns bool or None if unparseable."""
        cleaned = re.sub(r'[^0-9.\-]', '', text)
        if not cleaned:
            return None
        try:
            output_num = float(cleaned)
            expected_num = float(expected)
            if expected_num == 0:
                return abs(output_num) <= tolerance
            return abs(output_num - expected_num) / abs(expected_num) <= tolerance
        except (ValueError, TypeError):
            return None

    # Try last line first (agents often put the final answer on the last line)
    last_line = _extract_last_line_text(output)
    if last_line:
        result = _check_num(last_line)
        if result is True:
            return True

    # Try full output (only useful for short outputs)
    answer = _extract_answer_text(output)
    if len(answer) < 50:
        result = _check_num(answer)
        if result is not None:
            return result

    return False


def verify_set_equals(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None:
        return False
    case_sensitive = config.get("case_sensitive", False)
    expected_list = expected if isinstance(expected, list) else [expected]

    # Try to extract a JSON list from the output (handles code blocks, embedded JSON, etc.)
    output_list = _extract_json_from_output(output, expected_type=list)

    if output_list is None:
        # Fallback: try last line as JSON
        last_line = _extract_last_line_text(output)
        if last_line:
            try:
                parsed = json.loads(last_line)
                if isinstance(parsed, list):
                    output_list = parsed
            except (json.JSONDecodeError, ValueError):
                pass

    if output_list is None:
        # Final fallback: comma-separated splitting (only on short outputs)
        # Use raw output (not _extract_answer_text which strips commas)
        raw = output.strip()
        if len(raw) < 500:
            output_list = [s.strip().strip('"\'*_`') for s in raw.split(',')]
        else:
            return False

    if case_sensitive:
        return set(str(x).strip() for x in output_list) == set(str(x).strip() for x in expected_list)
    return (set(_normalize_string(str(x)) for x in output_list) ==
            set(_normalize_string(str(x)) for x in expected_list))


def verify_contains_all(output: str | None, expected: Any, config: dict[str, Any]) -> bool:
    if output is None or not isinstance(expected, dict):
        return False
    case_sensitive = config.get("case_sensitive", False)

    output_data = _extract_json_from_output(output, expected_type=dict)
    if output_data is None:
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

    data = _extract_json_from_output(output)
    if data is None:
        return False

    try:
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
    except (KeyError, IndexError, ValueError, TypeError):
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


class MeetingContactEmailTemplate(TaskTemplate):
    template_id = "espocrm_meeting_contact_email"
    simulators = ["espocrm"]
    skill_tags = ["multi-hop", "relational", "navigation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_accounts = 2 + difficulty.value
        num_contacts_per = 2 + difficulty.value
        prefixes = rng.sample(COMPANY_PREFIXES, num_accounts)
        accounts = [f"{p} {rng.choice(COMPANY_SUFFIXES)}" for p in prefixes]
        target_account = accounts[0]

        contacts: list[dict[str, Any]] = []
        first_pool = list(FIRST_NAMES)
        last_pool = list(LAST_NAMES)
        rng.shuffle(first_pool)
        rng.shuffle(last_pool)
        name_iter = iter(zip(first_pool, last_pool))

        for account in accounts:
            for _ in range(num_contacts_per):
                fn, ln = next(name_iter, (rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)))
                contacts.append({
                    "first_name": fn, "last_name": ln,
                    "email": f"{fn.lower()}.{ln.lower()}@{rng.choice(EMAIL_DOMAINS)}",
                    "account": account,
                })

        target_contact = contacts[0]
        meeting_subjects = rng.sample(MEETING_SUBJECTS, min(len(MEETING_SUBJECTS), 4 + difficulty.value * 2))
        target_meeting = meeting_subjects[0]

        meetings: list[dict[str, Any]] = []
        for i, subj in enumerate(meeting_subjects):
            attendees = [target_contact] if i == 0 else [rng.choice(contacts[num_contacts_per:])]
            meetings.append({"name": subj, "account": target_account if i == 0 else rng.choice(accounts[1:]), "contacts": attendees})

        return {
            "accounts": accounts, "contacts": contacts, "meetings": meetings,
            "target_account": target_account, "target_meeting": target_meeting,
            "target_contact": target_contact,
        }

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = []
        for acct in params["accounts"]:
            required_data.append({"entity_type": "Account", "name": acct})
        for c in params["contacts"]:
            required_data.append({"entity_type": "Contact", "firstName": c["first_name"], "lastName": c["last_name"], "emailAddress": c["email"], "link_to_account": c["account"]})
        for m in params["meetings"]:
            attendee_names = [f"{c['first_name']} {c['last_name']}" for c in m["contacts"]]
            required_data.append({"entity_type": "Meeting", "name": m["name"], "link_to_account": m["account"], "link_to_contacts": attendee_names})
        return [format_data_generation_message(data_description="Create accounts, contacts, and meetings with links.", required_data=required_data, task_name="Meeting Contact Email")]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["target_contact"]["email"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        tc = params["target_contact"]
        full_name = f"{tc['first_name']} {tc['last_name']}"
        if difficulty == DifficultyLevel.EASY:
            return f"{base}What is the email address of the contact named {full_name}? Return ONLY the email address as plain text."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Find the meeting called \"{params['target_meeting']}\". Who is the contact attending that meeting? Return ONLY their email address as plain text."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Find the account \"{params['target_account']}\". Look at the meetings associated with that account. Find the contact who attended the meeting \"{params['target_meeting']}\". Return ONLY that contact's email address as plain text."
        else:
            return f"{base}Find the account that has the most meetings. Among those meetings, find the one called \"{params['target_meeting']}\" and identify the contact who attended it. Return ONLY that contact's email address as plain text."


class AccountTotalRevenueTemplate(TaskTemplate):
    template_id = "espocrm_account_total_revenue"
    simulators = ["espocrm"]
    skill_tags = ["aggregation", "grouping", "arithmetic"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_accounts = 3 + difficulty.value
        prefixes = rng.sample(COMPANY_PREFIXES, num_accounts)
        accounts = [f"{p} {rng.choice(COMPANY_SUFFIXES)}" for p in prefixes]

        all_opps: list[dict[str, Any]] = []
        deal_pool = list(DEAL_NAMES)
        rng.shuffle(deal_pool)
        deal_iter = iter(deal_pool)

        account_totals: dict[str, int] = {}
        for account in accounts:
            n_opps = rng.randint(3, 5 + difficulty.value)
            total = 0
            for _ in range(n_opps):
                deal = next(deal_iter, f"Deal {len(all_opps)}")
                amt = rng.randint(500_000, 10_000_000)
                all_opps.append({"name": f"{account} - {deal}", "account": account, "amount": amt, "stage": rng.choice(OPPORTUNITY_STAGES)})
                total += amt
            account_totals[account] = total

        # Ensure first account has the highest total
        target = accounts[0]
        max_other = max((v for k, v in account_totals.items() if k != target), default=0)
        if account_totals[target] <= max_other:
            boost_opps = [o for o in all_opps if o["account"] == target]
            boost_opps[0]["amount"] += (max_other - account_totals[target] + 100_000)
            account_totals[target] = sum(o["amount"] for o in all_opps if o["account"] == target)

        return {"accounts": accounts, "opportunities": all_opps, "target_account": target, "target_total": account_totals[target]}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        clear_cmd = "Delete ALL existing Opportunity records from the EspoCRM database."
        required_data: list[dict[str, Any]] = []
        for acct in params["accounts"]:
            required_data.append({"entity_type": "Account", "name": acct})
        for opp in params["opportunities"]:
            required_data.append({"entity_type": "Opportunity", "name": opp["name"], "amount": opp["amount"], "stage": opp["stage"], "link_to_account": opp["account"]})
        create_cmd = format_data_generation_message(data_description="Create accounts and opportunities.", required_data=required_data, task_name="Account Total Revenue")
        return [clear_cmd, create_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["target_account"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        if difficulty == DifficultyLevel.EASY:
            return f"{base}Which account has the highest total opportunity value (sum of all opportunity amounts)? Return ONLY the account name as plain text."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Calculate the total opportunity value for each account by summing all their opportunity amounts. Which account has the highest total? Return ONLY the account name as plain text."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Among accounts that have at least 3 opportunities, which account has the highest total opportunity value? Return ONLY the account name as plain text."
        else:
            return f"{base}For every account, sum only the opportunities that are in 'Closed Won' or 'Negotiation/Review' stage. Which account has the highest total among those filtered opportunities? If no account has any such opportunities, consider all stages instead. Return ONLY the account name as plain text."


class LeadConversionCountTemplate(TaskTemplate):
    template_id = "espocrm_lead_conversion_count"
    simulators = ["espocrm"]
    skill_tags = ["counting", "date_filtering"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        total_leads = 6 + difficulty.value * 4
        target_month = rng.randint(1, 12)
        target_year = 2025
        converted_in_range = 0
        leads: list[dict[str, Any]] = []

        for i in range(total_leads):
            fn = rng.choice(FIRST_NAMES)
            ln = rng.choice(LAST_NAMES)
            is_converted = rng.random() < 0.5
            if is_converted:
                month = target_month if rng.random() < 0.4 else rng.randint(1, 12)
                day = rng.randint(5, 25)  # avoid month boundaries (UTC→local TZ shift)
                converted_at = f"{target_year}-{month:02d}-{day:02d}"
                if month == target_month:
                    converted_in_range += 1
            else:
                converted_at = None
            leads.append({"firstName": fn, "lastName": ln, "status": "Converted" if is_converted else rng.choice(["New", "Assigned", "In Process"]), "converted_at": converted_at})

        # Ensure at least 1 converted in range
        if converted_in_range == 0:
            leads[0]["status"] = "Converted"
            leads[0]["converted_at"] = f"{target_year}-{target_month:02d}-15"
            converted_in_range = 1

        month_name = ["January","February","March","April","May","June","July","August","September","October","November","December"][target_month - 1]
        return {"leads": leads, "target_month": target_month, "target_year": target_year, "month_name": month_name, "expected_count": converted_in_range}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        clear_cmd = "Delete ALL existing Lead records from the EspoCRM database."
        required_data = [{"entity_type": "Lead", "firstName": l["firstName"], "lastName": l["lastName"], "status": l["status"], "convertedAt": l["converted_at"]} for l in params["leads"]]
        create_cmd = format_data_generation_message(data_description="Create leads with conversion statuses.", required_data=required_data, task_name="Lead Conversion Count")
        return [clear_cmd, create_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["expected_count"]

    def get_verification_type(self) -> str:
        return "numeric_tolerance"

    def get_verification_config(self) -> dict[str, Any]:
        return {"tolerance": 0.01}

    def get_answer_format(self) -> str:
        return "number"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        mn = params["month_name"]
        yr = params["target_year"]
        if difficulty == DifficultyLevel.EASY:
            return f"{base}How many leads have the status 'Converted' with a conversion date in {mn} {yr}? Return ONLY the number."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Count the number of leads that were converted during {mn} {yr}. Return ONLY the number."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Among all leads in the system, how many were converted specifically in {mn} {yr}? Do not count leads converted in other months. Return ONLY the number."
        else:
            return f"{base}Find all leads. Determine how many were converted in {mn} {yr}. Then calculate what percentage of ALL leads this represents. Return ONLY the count of converted leads in that month as a number."


class OverdueTasksTemplate(TaskTemplate):
    template_id = "espocrm_overdue_tasks"
    simulators = ["espocrm"]
    skill_tags = ["date_comparison", "listing", "filtering"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_users = 2 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_users)
        last_pool = rng.sample(LAST_NAMES, num_users)
        users = [{"first_name": f, "last_name": l} for f, l in zip(first_pool, last_pool)]
        target_user = users[0]

        tasks: list[dict[str, Any]] = []
        overdue_names: list[str] = []
        task_names_pool = ["Follow up with client", "Prepare report", "Send proposal", "Review contract", "Update CRM records", "Schedule demo", "Complete onboarding", "File quarterly report", "Audit data entry", "Send reminder email", "Prepare presentation", "Review feedback", "Update documentation", "Plan meeting agenda", "Finalize budget"]
        rng.shuffle(task_names_pool)
        name_iter = iter(task_names_pool)

        for user in users:
            n_tasks = 3 + difficulty.value
            for _ in range(n_tasks):
                tname = next(name_iter, f"Task {len(tasks)}")
                is_overdue = rng.random() < 0.4
                if is_overdue:
                    due = f"2025-{rng.randint(1,6):02d}-{rng.randint(5,25):02d}"
                else:
                    due = f"2026-{rng.randint(6,12):02d}-{rng.randint(5,25):02d}"
                status = rng.choice(["Not Started", "Started"]) if is_overdue else rng.choice(["Not Started", "Started", "Completed"])
                assigned_to = f"{user['first_name']} {user['last_name']}"
                tasks.append({"name": tname, "due_date": due, "status": status, "assigned_to": assigned_to})
                if user == target_user and is_overdue and status != "Completed":
                    overdue_names.append(tname)

        if not overdue_names:
            tasks[0]["due_date"] = "2025-01-15"
            tasks[0]["status"] = "Not Started"
            overdue_names.append(tasks[0]["name"])

        return {"users": users, "tasks": tasks, "target_user": target_user, "overdue_task_names": sorted(overdue_names)}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        clear_cmd = "Delete ALL existing Task records from the EspoCRM database."
        required_data: list[dict[str, Any]] = []
        for t in params["tasks"]:
            required_data.append({"entity_type": "Task", "name": t["name"], "dateEnd": t["due_date"], "status": t["status"], "assignedUserName": t["assigned_to"]})
        create_cmd = format_data_generation_message(data_description="Create tasks with assigned users and due dates.", required_data=required_data, task_name="Overdue Tasks")
        return [clear_cmd, create_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["overdue_task_names"]

    def get_verification_type(self) -> str:
        return "set_equals"

    def get_answer_format(self) -> str:
        return "json_list"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        tu = params["target_user"]
        name = f"{tu['first_name']} {tu['last_name']}"
        if difficulty == DifficultyLevel.EASY:
            return f"{base}List all tasks assigned to {name} that have a due date in the past and are not completed. Return ONLY a JSON list of task names."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Find all overdue tasks (past due date, not completed) assigned to {name}. Return ONLY a JSON list of task names."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Among all users, find the one named {name}. List their tasks that are overdue (due date before today and status is not 'Completed'). Return ONLY a JSON list of task names."
        else:
            return f"{base}Find all tasks in the system. Identify which ones are overdue and not completed. Among those, filter to only tasks assigned to {name}. Return ONLY a JSON list of those task names."


class ContactActivitySummaryTemplate(TaskTemplate):
    template_id = "espocrm_contact_activity_summary"
    simulators = ["espocrm"]
    skill_tags = ["multi-entity", "counting", "navigation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_contacts = 3 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_contacts)
        last_pool = rng.sample(LAST_NAMES, num_contacts)
        contacts = [{"first_name": f, "last_name": l, "email": f"{f.lower()}.{l.lower()}@{rng.choice(EMAIL_DOMAINS)}"} for f, l in zip(first_pool, last_pool)]
        target = contacts[0]

        meetings: list[dict[str, Any]] = []
        calls: list[dict[str, Any]] = []
        meeting_pool = list(MEETING_SUBJECTS)
        rng.shuffle(meeting_pool)
        mi = iter(meeting_pool)

        target_meetings = rng.randint(2, 4 + difficulty.value)
        target_calls = rng.randint(1, 3 + difficulty.value)

        for _ in range(target_meetings):
            meetings.append({"name": next(mi, f"Meeting {len(meetings)}"), "contact": f"{target['first_name']} {target['last_name']}"})
        for _ in range(target_calls):
            calls.append({"name": f"Call with {target['first_name']} - {rng.randint(100,999)}", "contact": f"{target['first_name']} {target['last_name']}"})

        # Distractor activities for other contacts
        for c in contacts[1:]:
            cn = f"{c['first_name']} {c['last_name']}"
            for _ in range(rng.randint(1, 3)):
                meetings.append({"name": next(mi, f"Meeting {len(meetings)}"), "contact": cn})
            for _ in range(rng.randint(0, 2)):
                calls.append({"name": f"Call with {c['first_name']} - {rng.randint(100,999)}", "contact": cn})

        return {"contacts": contacts, "meetings": meetings, "calls": calls, "target_contact": target, "expected_total": target_meetings + target_calls, "expected_meetings": target_meetings, "expected_calls": target_calls}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = []
        for c in params["contacts"]:
            required_data.append({"entity_type": "Contact", "firstName": c["first_name"], "lastName": c["last_name"], "emailAddress": c["email"]})
        for m in params["meetings"]:
            required_data.append({"entity_type": "Meeting", "name": m["name"], "link_to_contacts": [m["contact"]]})
        for call in params["calls"]:
            required_data.append({"entity_type": "Call", "name": call["name"], "link_to_contacts": [call["contact"]]})
        return [format_data_generation_message(data_description="Create contacts, meetings, and calls with links.", required_data=required_data, task_name="Contact Activity Summary")]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["expected_total"]

    def get_verification_type(self) -> str:
        return "numeric_tolerance"

    def get_verification_config(self) -> dict[str, Any]:
        return {"tolerance": 0.01}

    def get_answer_format(self) -> str:
        return "number"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        tc = params["target_contact"]
        name = f"{tc['first_name']} {tc['last_name']}"
        if difficulty == DifficultyLevel.EASY:
            return f"{base}How many meetings and calls combined does the contact {name} have? Return ONLY the total number."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Find the contact {name}. Count all their associated meetings and calls. Return ONLY the total number."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Look at all contacts. Find {name} and count the total number of activities (meetings + calls) associated with them. Return ONLY the total number."
        else:
            return f"{base}Among all contacts, find the one with the email {tc['email']}. Count all meetings and calls associated with that contact. Return ONLY the total number."


class CaseResolutionTimeTemplate(TaskTemplate):
    template_id = "espocrm_case_resolution_time"
    simulators = ["espocrm"]
    skill_tags = ["date_arithmetic", "aggregation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        target_month = rng.randint(1, 10)
        target_year = 2025
        num_cases = 4 + difficulty.value * 3
        cases: list[dict[str, Any]] = []
        resolution_days_in_month: list[int] = []

        for i in range(num_cases):
            month = target_month if rng.random() < 0.5 else rng.randint(1, 12)
            day_start = rng.randint(5, 18)  # avoid month boundaries (UTC→local TZ shift)
            days_to_resolve = rng.randint(1, 8)
            created = f"{target_year}-{month:02d}-{day_start:02d}"
            resolved_day = min(day_start + days_to_resolve, 28)
            resolved = f"{target_year}-{month:02d}-{resolved_day:02d}"
            cases.append({"name": f"Case-{i+1:04d}", "status": "Closed", "created_at": created, "resolved_at": resolved, "resolution_days": resolved_day - day_start})
            if month == target_month:
                resolution_days_in_month.append(resolved_day - day_start)

        if not resolution_days_in_month:
            cases[0]["created_at"] = f"{target_year}-{target_month:02d}-05"
            cases[0]["resolved_at"] = f"{target_year}-{target_month:02d}-10"
            cases[0]["resolution_days"] = 5
            resolution_days_in_month = [5]

        avg_days = round(sum(resolution_days_in_month) / len(resolution_days_in_month), 1)
        month_name = ["January","February","March","April","May","June","July","August","September","October","November","December"][target_month - 1]

        return {"cases": cases, "target_month": target_month, "target_year": target_year, "month_name": month_name, "expected_avg_days": avg_days}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data = [{"entity_type": "Case", "name": c["name"], "status": c["status"], "createdAt": c["created_at"], "closedAt": c["resolved_at"]} for c in params["cases"]]
        return [format_data_generation_message(data_description="Create cases with created and closed dates.", required_data=required_data, task_name="Case Resolution Time")]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["expected_avg_days"]

    def get_verification_type(self) -> str:
        return "numeric_tolerance"

    def get_verification_config(self) -> dict[str, Any]:
        return {"tolerance": 0.15}

    def get_answer_format(self) -> str:
        return "number"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        mn, yr = params["month_name"], params["target_year"]
        if difficulty == DifficultyLevel.EASY:
            return f"{base}What is the average resolution time (in days) for cases closed in {mn} {yr}? Calculate the days between creation and closure for each case. Return ONLY the number (rounded to 1 decimal)."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Find all cases that were closed in {mn} {yr}. Calculate the average number of days between when each case was created and when it was closed. Return ONLY the number rounded to 1 decimal."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Among all closed cases, filter to those resolved in {mn} {yr}. Compute the average days from creation to closure. Return ONLY the number rounded to 1 decimal."
        else:
            return f"{base}Analyze all cases in the system. Find those closed in {mn} {yr}. For each, compute the resolution time in days (closed date minus created date). Return ONLY the average resolution time rounded to 1 decimal."


class CallDurationAnalysisTemplate(TaskTemplate):
    template_id = "espocrm_call_duration_analysis"
    simulators = ["espocrm"]
    skill_tags = ["numeric_aggregation", "grouping"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_users = 3 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_users)
        last_pool = rng.sample(LAST_NAMES, num_users)
        users = [{"first_name": f, "last_name": l} for f, l in zip(first_pool, last_pool)]

        calls: list[dict[str, Any]] = []
        user_totals: dict[str, int] = {}

        for user in users:
            uname = f"{user['first_name']} {user['last_name']}"
            n_calls = rng.randint(3, 5 + difficulty.value)
            total = 0
            for j in range(n_calls):
                dur = rng.randint(5, 120)
                calls.append({"name": f"Call {uname} #{j+1}", "assigned_to": uname, "duration_minutes": dur})
                total += dur
            user_totals[uname] = total

        # Ensure first user has the most
        target_name = f"{users[0]['first_name']} {users[0]['last_name']}"
        max_other = max((v for k, v in user_totals.items() if k != target_name), default=0)
        if user_totals[target_name] <= max_other:
            user_calls = [c for c in calls if c["assigned_to"] == target_name]
            user_calls[0]["duration_minutes"] += (max_other - user_totals[target_name] + 10)
            user_totals[target_name] = sum(c["duration_minutes"] for c in calls if c["assigned_to"] == target_name)

        return {"users": users, "calls": calls, "target_user": users[0], "target_total_minutes": user_totals[target_name]}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data = [{"entity_type": "Call", "name": c["name"], "assignedUserName": c["assigned_to"], "durationMinutes": c["duration_minutes"]} for c in params["calls"]]
        return [format_data_generation_message(data_description="Create calls with durations and assigned users.", required_data=required_data, task_name="Call Duration Analysis")]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        tu = params["target_user"]
        return f"{tu['first_name']} {tu['last_name']}"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using an EspoCRM application. "
        if difficulty == DifficultyLevel.EASY:
            return f"{base}Which user has the most total call duration (sum of all call durations)? Return ONLY the user's full name as plain text."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}Look at all calls in the system. Sum up the duration for each assigned user. Which user has the highest total? Return ONLY the user's full name as plain text."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Analyze all calls. Group them by assigned user and compute the total duration for each user. Identify the user with the longest total call duration. Return ONLY their full name as plain text."
        else:
            return f"{base}Find all calls in the system. For each user, compute the total call duration. Identify the user whose total call duration exceeds all others. Return ONLY that user's full name as plain text."


# ===================== Cross-App Templates =====================

class CrossAppUserLookupTemplate(TaskTemplate):
    template_id = "cross_app_user_lookup"
    simulators = ["espocrm", "mattermost"]
    skill_tags = ["cross-app", "navigation", "multi-hop"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_users = 3 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_users)
        last_pool = rng.sample(LAST_NAMES, num_users)

        users: list[dict[str, Any]] = []
        for f, l in zip(first_pool, last_pool):
            mm_username = f"{f.lower()}.{l.lower()}"
            users.append({"first_name": f, "last_name": l, "email": f"{f.lower()}.{l.lower()}@{rng.choice(EMAIL_DOMAINS)}", "mattermost_username": mm_username})

        target_user = users[0]
        # Create a deal that the target user closed
        deal_name = f"{rng.choice(COMPANY_PREFIXES)} {rng.choice(COMPANY_SUFFIXES)} - {rng.choice(DEAL_NAMES)}"
        # Distractor deals
        distractor_deals = [f"{rng.choice(COMPANY_PREFIXES)} {rng.choice(COMPANY_SUFFIXES)} - {rng.choice(DEAL_NAMES)}" for _ in range(2 + difficulty.value)]

        return {"users": users, "target_user": target_user, "target_deal": deal_name, "distractor_deals": distractor_deals}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = []
        tu = params["target_user"]
        # CRM users and opportunities
        for u in params["users"]:
            required_data.append({"entity_type": "User", "firstName": u["first_name"], "lastName": u["last_name"], "emailAddress": u["email"]})
        required_data.append({"entity_type": "Opportunity", "name": params["target_deal"], "stage": "Closed Won", "amount": 500000, "assignedUserName": f"{tu['first_name']} {tu['last_name']}"})
        for dd in params["distractor_deals"]:
            other = params["users"][1]
            required_data.append({"entity_type": "Opportunity", "name": dd, "stage": "Closed Won", "amount": 100000, "assignedUserName": f"{other['first_name']} {other['last_name']}"})
        crm_cmd = format_data_generation_message(data_description="Create users and opportunities in CRM.", required_data=required_data, task_name="Cross App User Lookup - CRM")

        mm_data: list[dict[str, Any]] = []
        for u in params["users"]:
            mm_data.append({"entity_type": "MattermostUser", "username": u["mattermost_username"], "email": u["email"], "first_name": u["first_name"], "last_name": u["last_name"]})
        mm_cmd = format_data_generation_message(data_description="Create Mattermost users matching CRM users.", required_data=mm_data, task_name="Cross App User Lookup - Mattermost")

        return [crm_cmd, mm_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["target_user"]["mattermost_username"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using EspoCRM and Mattermost. "
        if difficulty == DifficultyLevel.EASY:
            tu = params["target_user"]
            return f"{base}Find the Mattermost username for {tu['first_name']} {tu['last_name']}. Return ONLY the Mattermost username as plain text."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}In the CRM, find who closed the deal \"{params['target_deal']}\". Then find their Mattermost username. Return ONLY the Mattermost username as plain text."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}In the CRM, find the 'Closed Won' opportunity with the highest amount. Identify the user assigned to that deal. Then find that person's Mattermost username. Return ONLY the Mattermost username as plain text."
        else:
            return f"{base}In the CRM, find all 'Closed Won' opportunities. Identify the user assigned to the deal with the highest amount. Then look up that person in Mattermost by matching their email address. Return ONLY their Mattermost username as plain text."


class CrossAppAnnouncementTemplate(TaskTemplate):
    template_id = "cross_app_announcement"
    simulators = ["espocrm", "mattermost"]
    skill_tags = ["cross-app", "search", "correlation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        event_name = rng.choice(MEETING_SUBJECTS)
        event_date = f"2025-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}"
        mm_post_content = f"Reminder: {event_name} is scheduled for {event_date}. Please prepare accordingly."
        mm_channel = rng.choice(["general", "announcements", "team-updates", "sales"])

        distractors = rng.sample([s for s in MEETING_SUBJECTS if s != event_name], min(3 + difficulty.value, len(MEETING_SUBJECTS) - 1))

        return {"event_name": event_name, "event_date": event_date, "mm_post_content": mm_post_content, "mm_channel": mm_channel, "distractor_events": distractors}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = [{"entity_type": "Meeting", "name": params["event_name"], "dateStart": params["event_date"]}]
        for d in params["distractor_events"]:
            required_data.append({"entity_type": "Meeting", "name": d})
        crm_cmd = format_data_generation_message(data_description="Create meetings in CRM.", required_data=required_data, task_name="Cross App Announcement - CRM")
        mm_cmd = f"In Mattermost, post the following message to the #{params['mm_channel']} channel: \"{params['mm_post_content']}\""
        return [crm_cmd, mm_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["mm_channel"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using EspoCRM and Mattermost. "
        if difficulty == DifficultyLevel.EASY:
            return f"{base}In Mattermost, find the post that mentions \"{params['event_name']}\". Which channel was it posted in? Return ONLY the channel name as plain text."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}In the CRM, find the meeting called \"{params['event_name']}\". Then search Mattermost for a post mentioning this meeting. Which channel was it posted in? Return ONLY the channel name."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}In the CRM, find the meeting scheduled on {params['event_date']}. Then search Mattermost for an announcement about that meeting. Which channel contains the announcement? Return ONLY the channel name."
        else:
            return f"{base}Look at all meetings in the CRM. Find the one scheduled on {params['event_date']}. Then search all Mattermost channels for a post related to that meeting. Return ONLY the channel name where the related post was found."


class CrossAppTeamRosterTemplate(TaskTemplate):
    template_id = "cross_app_team_roster"
    simulators = ["espocrm", "mattermost"]
    skill_tags = ["cross-app", "listing", "matching"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_team = 3 + difficulty.value
        num_others = 2 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_team + num_others)
        last_pool = rng.sample(LAST_NAMES, num_team + num_others)

        team_name = f"{rng.choice(COMPANY_PREFIXES)} Team"
        team_members: list[dict[str, Any]] = []
        for i in range(num_team):
            f, l = first_pool[i], last_pool[i]
            team_members.append({"first_name": f, "last_name": l, "email": f"{f.lower()}.{l.lower()}@{rng.choice(EMAIL_DOMAINS)}", "mattermost_username": f"{f.lower()}.{l.lower()}"})

        other_users: list[dict[str, Any]] = []
        for i in range(num_team, num_team + num_others):
            f, l = first_pool[i], last_pool[i]
            other_users.append({"first_name": f, "last_name": l, "email": f"{f.lower()}.{l.lower()}@{rng.choice(EMAIL_DOMAINS)}", "mattermost_username": f"{f.lower()}.{l.lower()}"})

        expected = sorted([m["mattermost_username"] for m in team_members])
        return {"team_name": team_name, "team_members": team_members, "other_users": other_users, "expected_usernames": expected}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = []
        all_users = params["team_members"] + params["other_users"]
        for u in all_users:
            required_data.append({"entity_type": "User", "firstName": u["first_name"], "lastName": u["last_name"], "emailAddress": u["email"]})

        team_data = [{"entity_type": "Team", "name": params["team_name"], "members": [f"{m['first_name']} {m['last_name']}" for m in params["team_members"]]}]
        required_data.extend(team_data)
        crm_cmd = format_data_generation_message(data_description="Create users and a team in CRM.", required_data=required_data, task_name="Cross App Team Roster - CRM")

        mm_data = [{"entity_type": "MattermostUser", "username": u["mattermost_username"], "email": u["email"], "first_name": u["first_name"], "last_name": u["last_name"]} for u in all_users]
        mm_cmd = format_data_generation_message(data_description="Create Mattermost users.", required_data=mm_data, task_name="Cross App Team Roster - Mattermost")
        return [crm_cmd, mm_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["expected_usernames"]

    def get_verification_type(self) -> str:
        return "set_equals"

    def get_answer_format(self) -> str:
        return "json_list"

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using EspoCRM and Mattermost. "
        tn = params["team_name"]
        if difficulty == DifficultyLevel.EASY:
            return f"{base}Find all members of the team \"{tn}\" in the CRM. Then find their Mattermost usernames by matching emails. Return ONLY a JSON list of Mattermost usernames."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}In the CRM, look up the team \"{tn}\". For each member, find their corresponding Mattermost username. Return ONLY a JSON list of Mattermost usernames."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}Find the team \"{tn}\" in the CRM. Get the email addresses of all team members. Match those emails to Mattermost users. Return ONLY a JSON list of their Mattermost usernames."
        else:
            return f"{base}In the CRM, find the team \"{tn}\". Identify all team members and their email addresses. Then search Mattermost for users with matching emails. Return ONLY a JSON list of their Mattermost usernames."


class CrossAppEscalationChainTemplate(TaskTemplate):
    template_id = "cross_app_escalation_chain"
    simulators = ["espocrm", "mattermost"]
    skill_tags = ["cross-app", "multi-hop", "navigation"]

    def generate_params(self, rng: random.Random, difficulty: DifficultyLevel) -> dict[str, Any]:
        num_users = 3 + difficulty.value
        first_pool = rng.sample(FIRST_NAMES, num_users)
        last_pool = rng.sample(LAST_NAMES, num_users)
        users = [{"first_name": f, "last_name": l, "email": f"{f.lower()}.{l.lower()}@{rng.choice(EMAIL_DOMAINS)}", "mattermost_username": f"{f.lower()}.{l.lower()}"} for f, l in zip(first_pool, last_pool)]

        target_user = users[0]
        case_name = f"Case-{rng.randint(1000,9999)}"
        mm_message = f"Escalation: {case_name} has been assigned to me for review. Will update by EOD."
        mm_channel = rng.choice(["support", "escalations", "general", "urgent"])

        return {"users": users, "target_user": target_user, "case_name": case_name, "mm_message": mm_message, "mm_channel": mm_channel}

    def build_datagen_commands(self, params: dict[str, Any]) -> list[str]:
        required_data: list[dict[str, Any]] = []
        tu = params["target_user"]
        for u in params["users"]:
            required_data.append({"entity_type": "User", "firstName": u["first_name"], "lastName": u["last_name"], "emailAddress": u["email"]})
        required_data.append({"entity_type": "Case", "name": params["case_name"], "status": "Open", "assignedUserName": f"{tu['first_name']} {tu['last_name']}"})
        crm_cmd = format_data_generation_message(data_description="Create users and a case.", required_data=required_data, task_name="Escalation Chain - CRM")

        mm_data = [{"entity_type": "MattermostUser", "username": u["mattermost_username"], "email": u["email"], "first_name": u["first_name"], "last_name": u["last_name"]} for u in params["users"]]
        mm_cmd = format_data_generation_message(data_description="Create Mattermost users.", required_data=mm_data, task_name="Escalation Chain - Mattermost")
        post_cmd = f"In Mattermost, as user {tu['mattermost_username']}, post the following message to #{params['mm_channel']}: \"{params['mm_message']}\""
        return [crm_cmd, mm_cmd, post_cmd]

    def extract_answer(self, params: dict[str, Any]) -> Any:
        return params["mm_channel"]

    def build_prompt(self, params: dict[str, Any], difficulty: DifficultyLevel) -> str:
        base = "You are using EspoCRM and Mattermost. "
        if difficulty == DifficultyLevel.EASY:
            tu = params["target_user"]
            return f"{base}In Mattermost, find the message posted by {tu['mattermost_username']} about \"{params['case_name']}\". Which channel was it posted in? Return ONLY the channel name."
        elif difficulty == DifficultyLevel.MEDIUM:
            return f"{base}In the CRM, find the case \"{params['case_name']}\". Who is it assigned to? Then find that person's Mattermost messages about this case. Which channel did they post in? Return ONLY the channel name."
        elif difficulty == DifficultyLevel.HARD:
            return f"{base}In the CRM, find the case \"{params['case_name']}\" and identify the assigned user. Look up that user's Mattermost account by email. Find their post mentioning this case. Return ONLY the Mattermost channel name where the post was made."
        else:
            return f"{base}Find all open cases in the CRM. Locate the case \"{params['case_name']}\" and determine the assigned user. Find that user in Mattermost via email match. Search their posts for any mention of this case number. Return ONLY the channel name where the escalation message was posted."


# ===================== Registry & Generation =====================

TEMPLATE_REGISTRY: dict[str, TaskTemplate] = {}


def _register(template: TaskTemplate) -> None:
    TEMPLATE_REGISTRY[template.template_id] = template


_register(HighestValueOpportunityTemplate())
_register(MeetingContactEmailTemplate())
_register(AccountTotalRevenueTemplate())
_register(LeadConversionCountTemplate())
_register(OverdueTasksTemplate())
_register(ContactActivitySummaryTemplate())
_register(CaseResolutionTimeTemplate())
_register(CallDurationAnalysisTemplate())
_register(CrossAppUserLookupTemplate())
_register(CrossAppAnnouncementTemplate())
_register(CrossAppTeamRosterTemplate())
_register(CrossAppEscalationChainTemplate())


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
