import html
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import psycopg

try:
    import spacy
    from spacy.matcher import PhraseMatcher
except ImportError:  # pragma: no cover - optional runtime fallback
    spacy = None
    PhraseMatcher = None

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

DB_DSN = os.getenv(
    "DATABASE_URL",
    "dbname=ict_labour_intelligence user=postgres password=postgres host=localhost port=5432",
)
SPACY_MODEL = os.getenv("SPACY_MODEL", "en_core_web_sm")


# ---------------------------------------------------------------------------
# Data structures & curated taxonomies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SkillSpec:
    skill_name: str
    skill_category: str
    taxonomy_code: str
    regex_patterns: tuple[str, ...]
    nlp_phrases: tuple[str, ...] = ()
    case_sensitive_regex: bool = False


@dataclass(frozen=True)
class ExtractedSkill:
    skill_name: str
    skill_category: str
    taxonomy_code: str
    confidence_score: Decimal
    extraction_method: str


SKILL_TAXONOMY: tuple[SkillSpec, ...] = (
    # Programming Languages
    SkillSpec(
        "Python",
        "Programming Language",
        "ICT-PROG-001",
        (r"\bpython\b",),
        ("python",),
    ),
    SkillSpec(
        "Java",
        "Programming Language",
        "ICT-PROG-002",
        (r"\bjava\b(?!\s*script)",),
        ("java",),
    ),
    SkillSpec(
        "JavaScript",
        "Programming Language",
        "ICT-PROG-003",
        (r"\b(?:java\s*script|js|es6)\b",),
        ("javascript", "java script"),
    ),
    SkillSpec(
        "TypeScript",
        "Programming Language",
        "ICT-PROG-004",
        (r"\btype\s*script\b",),
        ("typescript",),
    ),
    SkillSpec(
        "C#",
        "Programming Language",
        "ICT-PROG-005",
        (r"(?<![A-Za-z0-9_])c#(?![A-Za-z0-9_])", r"\bc\s*sharp\b"),
        ("c sharp",),
    ),
    SkillSpec(
        "C++",
        "Programming Language",
        "ICT-PROG-006",
        (r"(?<![A-Za-z0-9_])c\+\+(?![A-Za-z0-9_])",),
        (),
    ),
    SkillSpec(
        "C",
        "Programming Language",
        "ICT-PROG-007",
        (r"(?<![A-Za-z0-9_+#])C(?=\s*(?:,|/|programming\b|\band\s+C\+\+))",),
        (),
        case_sensitive_regex=True,
    ),
    SkillSpec(
        "Go",
        "Programming Language",
        "ICT-PROG-008",
        (r"\bgolang\b", r"(?<![A-Za-z0-9_])Go(?=\s*(?:,|/|\)|lang\b|language\b|developer\b))"),
        ("golang",),
        case_sensitive_regex=False,
    ),
    SkillSpec(
        "PHP",
        "Programming Language",
        "ICT-PROG-009",
        (r"\bphp\b",),
        ("php",),
    ),
    SkillSpec(
        "Ruby",
        "Programming Language",
        "ICT-PROG-010",
        (r"\bruby(?:\s+on\s+rails)?\b",),
        ("ruby", "ruby on rails"),
    ),
    SkillSpec(
        "Kotlin",
        "Programming Language",
        "ICT-PROG-011",
        (r"\bkotlin\b",),
        ("kotlin",),
    ),
    SkillSpec(
        "Swift",
        "Programming Language",
        "ICT-PROG-012",
        (r"\bswift(?:ui)?\b",),
        ("swift", "swiftui"),
    ),
    SkillSpec(
        "Rust",
        "Programming Language",
        "ICT-PROG-013",
        (r"\brust\b",),
        ("rust",),
    ),
    SkillSpec(
        "Scala",
        "Programming Language",
        "ICT-PROG-014",
        (r"\bscala\b",),
        ("scala",),
    ),
    SkillSpec(
        "R",
        "Programming Language",
        "ICT-PROG-015",
        (r"(?<![A-Za-z0-9_])R(?=\s*(?:,|/|programming\b|studio\b|\band\s+Python\b))", r"\brstudio\b"),
        ("rstudio",),
        case_sensitive_regex=True,
    ),
    SkillSpec(
        "SQL",
        "Programming Language",
        "ICT-PROG-016",
        (r"\b(?:sql|t-sql|pl/sql|plsql)\b",),
        ("sql", "t-sql", "pl/sql"),
    ),
    SkillSpec(
        "Bash / Shell",
        "Programming Language",
        "ICT-PROG-017",
        (r"\b(?:bash|shell\s+script(?:ing)?|powershell)\b",),
        ("bash", "shell scripting", "powershell"),
    ),
    SkillSpec(
        "Dart",
        "Programming Language",
        "ICT-PROG-018",
        (r"\bdart\b",),
        ("dart",),
    ),
    # Frameworks & Libraries
    SkillSpec(
        "React",
        "Framework & Library",
        "ICT-FWK-001",
        (r"\breact(?:\.?js)?\b",),
        ("react", "reactjs", "react.js"),
    ),
    SkillSpec(
        "Angular",
        "Framework & Library",
        "ICT-FWK-002",
        (r"\bangular(?:\.?js)?\b",),
        ("angular", "angularjs"),
    ),
    SkillSpec(
        "Vue.js",
        "Framework & Library",
        "ICT-FWK-003",
        (r"\bvue(?:\.?js)?\b",),
        ("vue", "vuejs", "vue.js"),
    ),
    SkillSpec(
        "Next.js",
        "Framework & Library",
        "ICT-FWK-004",
        (r"\bnext\.?js\b",),
        ("nextjs", "next.js"),
    ),
    SkillSpec(
        "Node.js",
        "Framework & Library",
        "ICT-FWK-005",
        (r"\bnode\.?js\b",),
        ("nodejs", "node.js"),
    ),
    SkillSpec(
        "Spring Boot",
        "Framework & Library",
        "ICT-FWK-006",
        (r"\bspring\s*boot\b", r"\bspring\s+framework\b"),
        ("spring boot", "spring framework"),
    ),
    SkillSpec(
        ".NET",
        "Framework & Library",
        "ICT-FWK-007",
        (r"(?<![A-Za-z0-9_])\.net(?:\s+core)?\b", r"\basp\.net\b", r"\bdotnet\b"),
        ("asp.net", "dotnet", ".net core"),
    ),
    SkillSpec(
        "Django",
        "Framework & Library",
        "ICT-FWK-008",
        (r"\bdjango\b",),
        ("django",),
    ),
    SkillSpec(
        "Flask",
        "Framework & Library",
        "ICT-FWK-009",
        (r"\bflask\b",),
        ("flask",),
    ),
    SkillSpec(
        "FastAPI",
        "Framework & Library",
        "ICT-FWK-010",
        (r"\bfastapi\b",),
        ("fastapi",),
    ),
    SkillSpec(
        "Laravel",
        "Framework & Library",
        "ICT-FWK-011",
        (r"\blaravel\b",),
        ("laravel",),
    ),
    SkillSpec(
        "Flutter",
        "Framework & Library",
        "ICT-FWK-012",
        (r"\bflutter\b",),
        ("flutter",),
    ),
    SkillSpec(
        "React Native",
        "Framework & Library",
        "ICT-FWK-013",
        (r"\breact\s+native\b",),
        ("react native",),
    ),
    SkillSpec(
        "REST API",
        "Framework & Library",
        "ICT-FWK-014",
        (r"\brest(?:ful)?\s*apis?\b",),
        ("rest api", "restful api"),
    ),
    SkillSpec(
        "GraphQL",
        "Framework & Library",
        "ICT-FWK-015",
        (r"\bgraphql\b",),
        ("graphql",),
    ),
    SkillSpec(
        "Microservices",
        "Framework & Library",
        "ICT-FWK-016",
        (r"\bmicroservices?\b",),
        ("microservices", "microservice"),
    ),
    # Cloud & DevOps
    SkillSpec(
        "AWS",
        "Cloud",
        "ICT-CLD-001",
        (r"\b(?:aws|amazon\s+web\s+services)\b",),
        ("aws", "amazon web services"),
    ),
    SkillSpec(
        "Microsoft Azure",
        "Cloud",
        "ICT-CLD-002",
        (r"\b(?:microsoft\s+)?azure\b",),
        ("azure", "microsoft azure"),
    ),
    SkillSpec(
        "Google Cloud Platform",
        "Cloud",
        "ICT-CLD-003",
        (r"\b(?:gcp|google\s+cloud(?:\s+platform)?)\b",),
        ("gcp", "google cloud", "google cloud platform"),
    ),
    SkillSpec(
        "Docker",
        "Cloud",
        "ICT-CLD-004",
        (r"\bdocker\b",),
        ("docker",),
    ),
    SkillSpec(
        "Kubernetes",
        "Cloud",
        "ICT-CLD-005",
        (r"\b(?:kubernetes|k8s)\b",),
        ("kubernetes", "k8s"),
    ),
    SkillSpec(
        "Terraform",
        "Cloud",
        "ICT-CLD-006",
        (r"\bterraform\b",),
        ("terraform",),
    ),
    SkillSpec(
        "Ansible",
        "Cloud",
        "ICT-CLD-007",
        (r"\bansible\b",),
        ("ansible",),
    ),
    SkillSpec(
        "CI/CD",
        "DevOps",
        "ICT-DEV-001",
        (r"\bci\s*/\s*cd\b", r"\bcontinuous\s+integration\b", r"\bcontinuous\s+delivery\b"),
        ("continuous integration", "continuous delivery", "continuous deployment"),
    ),
    SkillSpec(
        "Git",
        "DevOps",
        "ICT-DEV-002",
        (r"\b(?:git|github|gitlab|bitbucket)\b",),
        ("git", "github", "gitlab", "bitbucket"),
    ),
    SkillSpec(
        "Jenkins",
        "DevOps",
        "ICT-DEV-003",
        (r"\bjenkins\b",),
        ("jenkins",),
    ),
    SkillSpec(
        "Linux",
        "IT Infrastructure",
        "ICT-INF-001",
        (r"\b(?:linux|ubuntu|rhel|red\s+hat|centos)\b",),
        ("linux", "ubuntu", "red hat"),
    ),
    # Databases
    SkillSpec(
        "PostgreSQL",
        "Database",
        "ICT-DB-001",
        (r"\b(?:postgres(?:ql)?)\b",),
        ("postgresql", "postgres"),
    ),
    SkillSpec(
        "MySQL",
        "Database",
        "ICT-DB-002",
        (r"\b(?:mysql|mariadb)\b",),
        ("mysql", "mariadb"),
    ),
    SkillSpec(
        "Microsoft SQL Server",
        "Database",
        "ICT-DB-003",
        (r"\b(?:ms\s*sql|sql\s+server|mssql)\b",),
        ("sql server", "ms sql", "mssql"),
    ),
    SkillSpec(
        "Oracle Database",
        "Database",
        "ICT-DB-004",
        (r"\boracle(?:\s+db|\s+database)?\b",),
        ("oracle database", "oracle db"),
    ),
    SkillSpec(
        "MongoDB",
        "Database",
        "ICT-DB-005",
        (r"\bmongo\s*db\b",),
        ("mongodb",),
    ),
    SkillSpec(
        "Redis",
        "Database",
        "ICT-DB-006",
        (r"\bredis\b",),
        ("redis",),
    ),
    SkillSpec(
        "Elasticsearch",
        "Database",
        "ICT-DB-007",
        (r"\belastic\s*search\b",),
        ("elasticsearch",),
    ),
    SkillSpec(
        "Snowflake",
        "Database",
        "ICT-DB-008",
        (r"\bsnowflake\b",),
        ("snowflake",),
    ),
    SkillSpec(
        "BigQuery",
        "Database",
        "ICT-DB-009",
        (r"\bbig\s*query\b",),
        ("bigquery",),
    ),
    # Data & AI
    SkillSpec(
        "Power BI",
        "Data & Analytics",
        "ICT-DAT-001",
        (r"\bpower\s*bi\b",),
        ("power bi", "powerbi"),
    ),
    SkillSpec(
        "Tableau",
        "Data & Analytics",
        "ICT-DAT-002",
        (r"\btableau\b",),
        ("tableau",),
    ),
    SkillSpec(
        "Apache Spark",
        "Data & Analytics",
        "ICT-DAT-003",
        (r"\b(?:apache\s+)?(?:py)?spark\b",),
        ("apache spark", "pyspark"),
    ),
    SkillSpec(
        "Apache Kafka",
        "Data & Analytics",
        "ICT-DAT-004",
        (r"\b(?:apache\s+)?kafka\b",),
        ("kafka", "apache kafka"),
    ),
    SkillSpec(
        "Apache Airflow",
        "Data & Analytics",
        "ICT-DAT-005",
        (r"\b(?:apache\s+)?airflow\b",),
        ("airflow", "apache airflow"),
    ),
    SkillSpec(
        "ETL",
        "Data & Analytics",
        "ICT-DAT-006",
        (r"\betl\b", r"\bdata\s+pipeline(?:s)?\b"),
        ("etl", "data pipeline", "data pipelines"),
    ),
    SkillSpec(
        "Machine Learning",
        "Data & Analytics",
        "ICT-DAT-007",
        (r"\bmachine\s+learning\b", r"\bscikit[- ]?learn\b"),
        ("machine learning", "scikit-learn"),
    ),
    SkillSpec(
        "Deep Learning",
        "Data & Analytics",
        "ICT-DAT-008",
        (r"\b(?:deep\s+learning|tensorflow|pytorch)\b",),
        ("deep learning", "tensorflow", "pytorch"),
    ),
    SkillSpec(
        "Natural Language Processing",
        "Data & Analytics",
        "ICT-DAT-009",
        (r"\bnatural\s+language\s+processing\b", r"\bnlp\b", r"\bspacy\b"),
        ("natural language processing", "spacy"),
    ),
    SkillSpec(
        "Generative AI / LLMs",
        "Data & Analytics",
        "ICT-DAT-010",
        (r"\b(?:generative\s+ai|gen\s*ai|llms?|large\s+language\s+models?|langchain)\b",),
        ("generative ai", "genai", "large language model", "langchain"),
    ),
    SkillSpec(
        "Microsoft Excel",
        "Data & Analytics",
        "ICT-DAT-011",
        (r"\b(?:ms\s+|microsoft\s+)?excel\b",),
        ("microsoft excel", "excel"),
    ),
    # Cybersecurity
    SkillSpec(
        "Network Security",
        "Cybersecurity",
        "ICT-SEC-001",
        (r"\b(?:network\s+security|firewall(?:s)?|ids/ips|vpn)\b",),
        ("network security", "firewall", "firewalls"),
    ),
    SkillSpec(
        "SIEM / SOC",
        "Cybersecurity",
        "ICT-SEC-002",
        (r"\b(?:siem|splunk|qradar|sentinel|soc\s+analyst|security\s+operations)\b",),
        ("siem", "splunk", "security operations"),
    ),
    SkillSpec(
        "Penetration Testing",
        "Cybersecurity",
        "ICT-SEC-003",
        (r"\b(?:penetration\s+test(?:ing)?|pen\s*test(?:ing)?|vulnerability\s+assessment|vapt)\b",),
        ("penetration testing", "vulnerability assessment", "vapt"),
    ),
    SkillSpec(
        "ISO 27001 / Governance",
        "Cybersecurity",
        "ICT-SEC-004",
        (r"\b(?:iso\s*27001|nist|owasp|pdpa|gdpr|zero\s+trust)\b",),
        ("iso 27001", "nist", "owasp", "zero trust"),
    ),
    SkillSpec(
        "IAM",
        "Cybersecurity",
        "ICT-SEC-005",
        (r"\b(?:identity\s+and\s+access\s+management|iam|okta|single\s+sign[- ]on|sso)\b",),
        ("identity and access management", "okta"),
    ),
    # IT Infrastructure & Enterprise Systems
    SkillSpec(
        "Networking (TCP/IP & Cisco)",
        "IT Infrastructure",
        "ICT-INF-002",
        (r"\b(?:tcp/ip|cisco|ccna|ccnp|routing|switching|bgp|vlan|dns|dhcp)\b",),
        ("cisco", "ccna", "ccnp", "routing", "switching"),
    ),
    SkillSpec(
        "Windows Server / Active Directory",
        "IT Infrastructure",
        "ICT-INF-003",
        (r"\b(?:windows\s+server|active\s+directory|microsoft\s+365|office\s+365|o365|m365)\b",),
        ("windows server", "active directory", "microsoft 365", "office 365"),
    ),
    SkillSpec(
        "VMware / Virtualization",
        "IT Infrastructure",
        "ICT-INF-004",
        (r"\b(?:vmware|vsphere|esxi|hyper-v|virtualization)\b",),
        ("vmware", "vsphere", "virtualization"),
    ),
    SkillSpec(
        "ITIL / ServiceNow",
        "IT Infrastructure",
        "ICT-INF-005",
        (r"\b(?:itil|servicenow|service\s+now)\b",),
        ("itil", "servicenow"),
    ),
    SkillSpec(
        "SAP / ERP",
        "Enterprise Systems",
        "ICT-ENT-001",
        (r"\b(?:sap(?:\s+s/4hana|\s+abap|\s+fico|\s+mm|\s+sd)?|erp|salesforce|dynamics\s+365)\b",),
        ("sap", "erp", "salesforce", "dynamics 365"),
    ),
    # QA & Testing
    SkillSpec(
        "Test Automation",
        "QA & Testing",
        "ICT-QA-001",
        (r"\b(?:selenium|playwright|cypress|appium|jmeter|postman|automated\s+testing)\b",),
        ("selenium", "playwright", "cypress", "jmeter", "postman", "automated testing"),
    ),
    # Soft Skills & Methodologies
    SkillSpec(
        "Agile / Scrum",
        "Soft Skill",
        "ICT-SFT-001",
        (r"\b(?:agile|scrum|kanban|jira)\b",),
        ("agile", "scrum", "kanban", "jira"),
    ),
    SkillSpec(
        "Communication",
        "Soft Skill",
        "ICT-SFT-002",
        (r"\bcommunication\s+skills?\b", r"\bstrong\s+communication\b"),
        ("communication skills", "interpersonal skills"),
    ),
    SkillSpec(
        "Problem Solving",
        "Soft Skill",
        "ICT-SFT-003",
        (r"\bproblem[- ]solving\b", r"\banalytical\s+(?:skills?|thinking)\b"),
        ("problem solving", "analytical skills", "analytical thinking"),
    ),
    SkillSpec(
        "Leadership",
        "Soft Skill",
        "ICT-SFT-004",
        (r"\b(?:leadership|people\s+management|mentoring)\b",),
        ("leadership", "people management", "mentoring"),
    ),
    SkillSpec(
        "Stakeholder Management",
        "Soft Skill",
        "ICT-SFT-005",
        (r"\bstakeholder\s+management\b",),
        ("stakeholder management",),
    ),
    SkillSpec(
        "Project Management",
        "Soft Skill",
        "ICT-SFT-006",
        (r"\b(?:project\s+management|pmp|prince2)\b",),
        ("project management", "pmp", "prince2"),
    ),
)

# Role category mapping rules evaluated in priority order
ROLE_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Cybersecurity",
        (
            r"\bcyber\s*security\b",
            r"\binformation\s+security\b",
            r"\binfosec\b",
            r"\bsecurity\s+(?:engineer|analyst|architect|specialist|consultant|officer|manager|lead)\b",
            r"\bsoc\s+analyst\b",
            r"\bpenetration\s+tester\b",
            r"\bpentester\b",
            r"\bciso\b",
            r"\bdevsecops\b",
            r"\bgrc\b",
        ),
    ),
    (
        "Data Science & AI",
        (
            r"\bdata\s+scientist\b",
            r"\bmachine\s+learning\b",
            r"\bml\s+engineer\b",
            r"\bai\s+(?:engineer|scientist|specialist|researcher|architect|developer)\b",
            r"\bdeep\s+learning\b",
            r"\bnlp\s+engineer\b",
            r"\bcomputer\s+vision\b",
            r"\bgen\s*ai\b",
        ),
    ),
    (
        "Data Engineering",
        (
            r"\bdata\s+engineer\b",
            r"\bbig\s+data\b",
            r"\betl\s+developer\b",
            r"\bdata\s+architect\b",
            r"\bdata\s+platform\b",
            r"\bdatabase\s+(?:administrator|engineer|developer)\b",
            r"\bdba\b",
        ),
    ),
    (
        "Data Analyst",
        (
            r"\bdata\s+analyst\b",
            r"\bbusiness\s+intelligence\b",
            r"\bbi\s+(?:analyst|developer|engineer|consultant)\b",
            r"\banalytics\s+(?:analyst|engineer|specialist|manager|lead)\b",
            r"\breporting\s+analyst\b",
            r"\bpower\s*bi\b",
            r"\btableau\b",
        ),
    ),
    (
        "Cloud & DevOps",
        (
            r"\bdevops\b",
            r"\bsite\s+reliability\b",
            r"\bsre\b",
            r"\bcloud\s+(?:engineer|architect|specialist|consultant|administrator|developer)\b",
            r"\bplatform\s+engineer\b",
            r"\baws\s+(?:engineer|architect)\b",
            r"\bazure\s+(?:engineer|architect)\b",
            r"\bkubernetes\b",
        ),
    ),
    (
        "QA & Testing",
        (
            r"\bqa\b",
            r"\bquality\s+assurance\b",
            r"\btest\s+(?:engineer|analyst|lead|manager|automation)\b",
            r"\bsoftware\s+tester\b",
            r"\bsdet\b",
            r"\bautomation\s+tester\b",
        ),
    ),
    (
        "UI/UX & Product Design",
        (
            r"\bui\s*/?\s*ux\b",
            r"\bux\s*/?\s*ui\b",
            r"\buser\s+experience\b",
            r"\bproduct\s+designer\b",
            r"\bui\s+designer\b",
            r"\bux\s+(?:designer|researcher)\b",
        ),
    ),
    (
        "Enterprise Systems & ERP",
        (
            r"\bsap\b",
            r"\berp\b",
            r"\bsalesforce\b",
            r"\bdynamics\s+365\b",
            r"\boracle\s+(?:fusion|ebs|functional|consultant)\b",
            r"\bworkday\b",
            r"\bservicenow\b",
        ),
    ),
    (
        "IT Infrastructure",
        (
            r"\bnetwork\s+(?:engineer|administrator|specialist|architect|analyst)\b",
            r"\bsystem(?:s)?\s+(?:administrator|engineer|specialist|analyst)\b",
            r"\binfrastructure\b",
            r"\bsysadmin\b",
            r"\blinux\s+(?:administrator|engineer)\b",
            r"\bwindows\s+(?:administrator|engineer)\b",
            r"\bdata\s+center\b",
            r"\btelecom(?:munications)?\b",
        ),
    ),
    (
        "IT Support & Helpdesk",
        (
            r"\bhelp\s*desk\b",
            r"\bservice\s*desk\b",
            r"\bdesktop\s+support\b",
            r"\bit\s+support\b",
            r"\btechnical\s+support\b",
            r"\bapplication\s+support\b",
            r"\bit\s+technician\b",
            r"\bfield\s+(?:support|service)\b",
        ),
    ),
    (
        "IT Project & Product Management",
        (
            r"\bproject\s+manager\b",
            r"\bprogram\s+manager\b",
            r"\bproduct\s+manager\b",
            r"\bproduct\s+owner\b",
            r"\bscrum\s+master\b",
            r"\bdelivery\s+manager\b",
            r"\bit\s+manager\b",
            r"\bhead\s+of\s+(?:it|technology|engineering)\b",
            r"\bcto\b",
            r"\bcio\b",
        ),
    ),
    (
        "Business & Systems Analysis",
        (
            r"\bbusiness\s+analyst\b",
            r"\bsystems?\s+analyst\b",
            r"\bfunctional\s+(?:analyst|consultant)\b",
            r"\bsolution(?:s)?\s+architect\b",
            r"\benterprise\s+architect\b",
            r"\bit\s+consultant\b",
            r"\bpresales\b",
            r"\bpre-sales\b",
        ),
    ),
    (
        "Software Development",
        (
            r"\bsoftware\s+(?:engineer|developer|architect|programmer)\b",
            r"\bfull\s*[-]?\s*stack\b",
            r"\bfront\s*[-]?\s*end\b",
            r"\bback\s*[-]?\s*end\b",
            r"\bweb\s+developer\b",
            r"\bmobile\s+(?:developer|engineer)\b",
            r"\b(?:ios|android|flutter)\s+(?:developer|engineer)\b",
            r"\bapplication\s+developer\b",
            r"\b(?:java|python|php|\.net|dotnet|node|react|angular|vue|golang|c#|c\+\+)\s+(?:developer|engineer)\b",
            r"\bprogrammer\b",
            r"\bdeveloper\b",
            r"\bembedded\s+(?:software|engineer)\b",
        ),
    ),
)

# Canonical Malaysian state / region normalization
STATE_ALIASES: dict[str, str] = {
    "kuala lumpur": "Kuala Lumpur",
    "federal territory of kuala lumpur": "Kuala Lumpur",
    "wilayah persekutuan kuala lumpur": "Kuala Lumpur",
    "wp kuala lumpur": "Kuala Lumpur",
    "w.p. kuala lumpur": "Kuala Lumpur",
    "kl": "Kuala Lumpur",
    "selangor": "Selangor",
    "selangor darul ehsan": "Selangor",
    "putrajaya": "Putrajaya",
    "federal territory of putrajaya": "Putrajaya",
    "wilayah persekutuan putrajaya": "Putrajaya",
    "wp putrajaya": "Putrajaya",
    "penang": "Penang",
    "pulau pinang": "Penang",
    "johor": "Johor",
    "johor darul ta'zim": "Johor",
    "perak": "Perak",
    "perak darul ridzuan": "Perak",
    "melaka": "Melaka",
    "malacca": "Melaka",
    "negeri sembilan": "Negeri Sembilan",
    "pahang": "Pahang",
    "kedah": "Kedah",
    "kelantan": "Kelantan",
    "terengganu": "Terengganu",
    "perlis": "Perlis",
    "sabah": "Sabah",
    "sarawak": "Sarawak",
    "labuan": "Labuan",
    "federal territory of labuan": "Labuan",
    "klang valley": "Klang Valley",
    "remote": "Remote",
}

# Cities / suburbs mapped to (canonical_city, region_group_or_state)
CITY_TO_LOCATION: dict[str, tuple[str, str]] = {
    # Kuala Lumpur & Klang Valley
    "kuala lumpur": ("Kuala Lumpur", "Klang Valley"),
    "kl sentral": ("Kuala Lumpur", "Klang Valley"),
    "klcc": ("Kuala Lumpur", "Klang Valley"),
    "bangsar": ("Kuala Lumpur", "Klang Valley"),
    "bangsar south": ("Kuala Lumpur", "Klang Valley"),
    "mid valley": ("Kuala Lumpur", "Klang Valley"),
    "bukit bintang": ("Kuala Lumpur", "Klang Valley"),
    "mont kiara": ("Kuala Lumpur", "Klang Valley"),
    "damansara heights": ("Kuala Lumpur", "Klang Valley"),
    "kepong": ("Kuala Lumpur", "Klang Valley"),
    "setapak": ("Kuala Lumpur", "Klang Valley"),
    "wangsa maju": ("Kuala Lumpur", "Klang Valley"),
    "bukit jalil": ("Kuala Lumpur", "Klang Valley"),
    "cheras": ("Kuala Lumpur", "Klang Valley"),
    "sentul": ("Kuala Lumpur", "Klang Valley"),
    "petaling jaya": ("Petaling Jaya", "Klang Valley"),
    "pj": ("Petaling Jaya", "Klang Valley"),
    "damansara": ("Petaling Jaya", "Klang Valley"),
    "kota damansara": ("Petaling Jaya", "Klang Valley"),
    "mutiara damansara": ("Petaling Jaya", "Klang Valley"),
    "bandar utama": ("Petaling Jaya", "Klang Valley"),
    "ara damansara": ("Petaling Jaya", "Klang Valley"),
    "kelana jaya": ("Petaling Jaya", "Klang Valley"),
    "subang jaya": ("Subang Jaya", "Klang Valley"),
    "sunway": ("Subang Jaya", "Klang Valley"),
    "bandar sunway": ("Subang Jaya", "Klang Valley"),
    "usj": ("Subang Jaya", "Klang Valley"),
    "shah alam": ("Shah Alam", "Klang Valley"),
    "glenmarie": ("Shah Alam", "Klang Valley"),
    "setia alam": ("Shah Alam", "Klang Valley"),
    "cyberjaya": ("Cyberjaya", "Klang Valley"),
    "putrajaya": ("Putrajaya", "Klang Valley"),
    "puchong": ("Puchong", "Klang Valley"),
    "seri kembangan": ("Seri Kembangan", "Klang Valley"),
    "kajang": ("Kajang", "Klang Valley"),
    "bangi": ("Bangi", "Klang Valley"),
    "bandar baru bangi": ("Bangi", "Klang Valley"),
    "klang": ("Klang", "Klang Valley"),
    "port klang": ("Klang", "Klang Valley"),
    "ampang": ("Ampang", "Klang Valley"),
    "selayang": ("Selayang", "Klang Valley"),
    "rawang": ("Rawang", "Klang Valley"),
    "sepang": ("Sepang", "Klang Valley"),
    "sungai buloh": ("Sungai Buloh", "Klang Valley"),
    # Northern Region
    "george town": ("George Town", "Northern"),
    "georgetown": ("George Town", "Northern"),
    "penang": ("George Town", "Northern"),
    "pulau pinang": ("George Town", "Northern"),
    "bayan lepas": ("Bayan Lepas", "Northern"),
    "bayan baru": ("Bayan Lepas", "Northern"),
    "butterworth": ("Butterworth", "Northern"),
    "perai": ("Perai", "Northern"),
    "prai": ("Perai", "Northern"),
    "bukit mertajam": ("Bukit Mertajam", "Northern"),
    "batu kawan": ("Batu Kawan", "Northern"),
    "seberang perai": ("Seberang Perai", "Northern"),
    "ipoh": ("Ipoh", "Northern"),
    "taiping": ("Taiping", "Northern"),
    "kulim": ("Kulim", "Northern"),
    "alor setar": ("Alor Setar", "Northern"),
    "sungai petani": ("Sungai Petani", "Northern"),
    "kangar": ("Kangar", "Northern"),
    # Southern Region
    "johor bahru": ("Johor Bahru", "Southern"),
    "jb": ("Johor Bahru", "Southern"),
    "iskandar puteri": ("Iskandar Puteri", "Southern"),
    "nusajaya": ("Iskandar Puteri", "Southern"),
    "skudai": ("Johor Bahru", "Southern"),
    "senai": ("Senai", "Southern"),
    "pasir gudang": ("Pasir Gudang", "Southern"),
    "kulai": ("Kulai", "Southern"),
    "batu pahat": ("Batu Pahat", "Southern"),
    "muar": ("Muar", "Southern"),
    "kluang": ("Kluang", "Southern"),
    "melaka": ("Melaka", "Southern"),
    "malacca": ("Melaka", "Southern"),
    "ayer keroh": ("Melaka", "Southern"),
    "seremban": ("Seremban", "Southern"),
    "nilai": ("Nilai", "Southern"),
    # East Coast Region
    "kuantan": ("Kuantan", "East Coast"),
    "kota bharu": ("Kota Bharu", "East Coast"),
    "kuala terengganu": ("Kuala Terengganu", "East Coast"),
    "kemaman": ("Kemaman", "East Coast"),
    # East Malaysia
    "kota kinabalu": ("Kota Kinabalu", "East Malaysia"),
    "sandakan": ("Sandakan", "East Malaysia"),
    "tawau": ("Tawau", "East Malaysia"),
    "kuching": ("Kuching", "East Malaysia"),
    "miri": ("Miri", "East Malaysia"),
    "sibu": ("Sibu", "East Malaysia"),
    "bintulu": ("Bintulu", "East Malaysia"),
    "labuan": ("Labuan", "East Malaysia"),
    # Remote
    "remote": ("Remote", "Remote"),
}

STATE_TO_REGION_GROUP: dict[str, str] = {
    "Kuala Lumpur": "Klang Valley",
    "Selangor": "Klang Valley",
    "Putrajaya": "Klang Valley",
    "Klang Valley": "Klang Valley",
    "Penang": "Northern",
    "Perak": "Northern",
    "Kedah": "Northern",
    "Perlis": "Northern",
    "Johor": "Southern",
    "Melaka": "Southern",
    "Negeri Sembilan": "Southern",
    "Pahang": "East Coast",
    "Kelantan": "East Coast",
    "Terengganu": "East Coast",
    "Sabah": "East Malaysia",
    "Sarawak": "East Malaysia",
    "Labuan": "East Malaysia",
    "Remote": "Remote",
}

BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)show\s+(?:more|less)"),
    re.compile(r"(?i)apply\s+(?:now|on\s+company\s+site)"),
    re.compile(r"(?i)report\s+this\s+job(?:\s+advert)?"),
    re.compile(r"(?i)your\s+application\s+will\s+include\s+the\s+following\s+questions:?.*$", re.DOTALL),
    re.compile(r"(?i)be\s+careful\s+don'?t\s+provide\s+your\s+bank\s+or\s+credit\s+card\s+details.*$", re.DOTALL),
)


# ---------------------------------------------------------------------------
# 2.1 Clean & Deduplicate Data
# ---------------------------------------------------------------------------


def normalize_whitespace(text: str | None) -> str:
    """Collapse internal whitespace and strip leading/trailing spaces."""
    if not text:
        return ""
    return " ".join(text.split())


def strip_html(raw_text: str | None) -> str:
    """Remove HTML tags, scripts/styles, and portal boilerplate from text."""
    if not raw_text:
        return ""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_text)
    text = re.sub(r"(?i)<\s*(?:br|/p|/div|/li|/h[1-6]|tr)\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    for pattern in BOILERPLATE_PATTERNS:
        text = pattern.sub(" ", text)
    lines = [normalize_whitespace(line) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def build_clean_document_text(payload: dict[str, Any]) -> str:
    """Assemble a clean, boilerplate-free text corpus for skill & attribute extraction."""
    sections: list[str] = []

    title = normalize_whitespace(payload.get("title"))
    if title:
        sections.append(title)

    teaser = strip_html(payload.get("teaser"))
    if teaser:
        sections.append(teaser)

    bullets = payload.get("bullets")
    if isinstance(bullets, list):
        clean_bullets = [strip_html(str(b)) for b in bullets if b]
        if clean_bullets:
            sections.append("\n".join(clean_bullets))

    description = payload.get("description")
    if description:
        sections.append(strip_html(str(description)))
    elif payload.get("description_html"):
        sections.append(strip_html(str(payload["description_html"])))
    elif payload.get("raw_html"):
        sections.append(strip_html(str(payload["raw_html"])))

    return "\n".join(section for section in sections if section)


def fetch_unprocessed_raw_postings(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Load all unprocessed rows from raw_postings ordered chronologically."""
    query = """
        SELECT raw_posting_id, source, source_posting_id, url, scraped_at, raw_json
        FROM raw_postings
        WHERE COALESCE(processed, FALSE) = FALSE
        ORDER BY scraped_at ASC NULLS LAST, raw_posting_id ASC;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()

    records: list[dict[str, Any]] = []
    for raw_posting_id, source, source_posting_id, url, scraped_at, raw_json in rows:
        if isinstance(raw_json, str):
            try:
                payload = json.loads(raw_json)
            except json.JSONDecodeError:
                payload = {}
        elif isinstance(raw_json, dict):
            payload = raw_json
        else:
            payload = {}

        records.append(
            {
                "raw_posting_id": raw_posting_id,
                "source": (source or "").strip().lower(),
                "source_posting_id": (source_posting_id or "").strip(),
                "url": (url or "").strip(),
                "scraped_at": scraped_at,
                "raw_json": payload,
            }
        )
    return records


def get_existing_portal_posting_map(conn: psycopg.Connection) -> dict[tuple[str, str], int]:
    """Return mapping of (source, source_posting_id) -> posting_id already in postings_fact."""
    query = """
        SELECT LOWER(rp.source), rp.source_posting_id, pf.posting_id
        FROM postings_fact pf
        JOIN raw_postings rp ON rp.raw_posting_id = pf.raw_posting_id
        WHERE rp.source_posting_id IS NOT NULL;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        return {(row[0], row[1]): row[2] for row in cur.fetchall()}


# ---------------------------------------------------------------------------
# 2.2 Extract Skills & Entities (Regex + spaCy NLP)
# ---------------------------------------------------------------------------


class SkillExtractor:
    """Extracts curated ICT skills using regex rules and spaCy NLP tokenization."""

    def __init__(self, taxonomy: tuple[SkillSpec, ...] = SKILL_TAXONOMY) -> None:
        self.taxonomy = taxonomy
        self.spec_by_name: dict[str, SkillSpec] = {spec.skill_name: spec for spec in taxonomy}
        self._compiled_regex: list[tuple[SkillSpec, list[re.Pattern[str]]]] = []
        for spec in taxonomy:
            flags = 0 if spec.case_sensitive_regex else re.IGNORECASE
            compiled = [re.compile(pat, flags) for pat in spec.regex_patterns]
            self._compiled_regex.append((spec, compiled))

        self.nlp = None
        self.phrase_matcher = None
        self._init_spacy()

    def _init_spacy(self) -> None:
        if spacy is None or PhraseMatcher is None:
            logger.warning("spaCy is not installed; falling back to regex-only skill extraction.")
            return

        try:
            self.nlp = spacy.load(SPACY_MODEL, disable=["ner", "parser"])
            logger.info("Loaded spaCy model '%s' for NLP skill extraction.", SPACY_MODEL)
        except OSError:
            self.nlp = spacy.blank("en")
            logger.warning(
                "spaCy model '%s' not found; using spacy.blank('en') tokenizer.",
                SPACY_MODEL,
            )

        self.phrase_matcher = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        for spec in self.taxonomy:
            if not spec.nlp_phrases:
                continue
            patterns = [self.nlp.make_doc(phrase) for phrase in spec.nlp_phrases]
            self.phrase_matcher.add(spec.skill_name, patterns)

    def extract(self, text: str) -> list[ExtractedSkill]:
        """Run both regex and spaCy NLP matchers and merge skill confidences."""
        if not text:
            return []

        regex_hits: set[str] = set()
        for spec, patterns in self._compiled_regex:
            if any(pattern.search(text) for pattern in patterns):
                regex_hits.add(spec.skill_name)

        nlp_hits: set[str] = set()
        if self.nlp is not None and self.phrase_matcher is not None:
            doc = self.nlp(text[:100_000])
            for match_id, _start, _end in self.phrase_matcher(doc):
                skill_name = self.nlp.vocab.strings[match_id]
                nlp_hits.add(skill_name)

            # Secondary lemma pass when a lemmatizer pipeline component is available
            if "lemmatizer" in self.nlp.pipe_names:
                lemmas_text = " ".join(
                    token.lemma_.lower()
                    for token in doc
                    if not token.is_space and token.lemma_
                )
                if lemmas_text:
                    lemma_doc = self.nlp.make_doc(lemmas_text)
                    for match_id, _start, _end in self.phrase_matcher(lemma_doc):
                        skill_name = self.nlp.vocab.strings[match_id]
                        nlp_hits.add(skill_name)

        results: list[ExtractedSkill] = []
        for skill_name in sorted(regex_hits | nlp_hits):
            spec = self.spec_by_name[skill_name]
            in_regex = skill_name in regex_hits
            in_nlp = skill_name in nlp_hits

            if in_regex and in_nlp:
                confidence = Decimal("0.98")
                method = "nlp"
            elif in_regex:
                confidence = Decimal("0.92")
                method = "regex"
            else:
                confidence = Decimal("0.85")
                method = "nlp"

            results.append(
                ExtractedSkill(
                    skill_name=spec.skill_name[:100],
                    skill_category=spec.skill_category[:50],
                    taxonomy_code=spec.taxonomy_code[:30],
                    confidence_score=confidence,
                    extraction_method=method[:20],
                )
            )

        return results


# ---------------------------------------------------------------------------
# 2.3 Normalize Attributes & Metadata
# ---------------------------------------------------------------------------


def map_role_category(
    title: str | None,
    payload: dict[str, Any],
) -> str:
    """Map raw job title and portal classifications to a standard ICT role category."""
    clean_title = normalize_whitespace(title)
    for category, patterns in ROLE_CATEGORY_RULES:
        if clean_title and any(re.search(pat, clean_title, re.IGNORECASE) for pat in patterns):
            return category[:60]

    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    secondary_parts = [
        payload.get("subclassification"),
        payload.get("classification"),
        " ".join(payload.get("classifications") or [])
        if isinstance(payload.get("classifications"), list)
        else None,
        criteria.get("Job function"),
        criteria.get("Subclassification"),
        criteria.get("Classification"),
    ]
    secondary_text = normalize_whitespace(" ".join(str(p) for p in secondary_parts if p))
    for category, patterns in ROLE_CATEGORY_RULES:
        if secondary_text and any(
            re.search(pat, secondary_text, re.IGNORECASE) for pat in patterns
        ):
            return category[:60]

    return "IT & Technology (Other)"


def _parse_salary_number(raw_num: str, has_k_suffix: bool) -> Decimal | None:
    cleaned = raw_num.replace(",", "").strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if has_k_suffix:
        value *= Decimal("1000")
    return value


def _normalize_salary_period(amount: Decimal, period_hint: str) -> Decimal:
    hint = period_hint.lower()
    if any(tok in hint for tok in ("year", "yr", "annum", "annual", "p.a", "/a")):
        amount = amount / Decimal("12")
    elif any(tok in hint for tok in ("hour", "/hr", "hr")):
        amount = amount * Decimal("160")
    elif any(tok in hint for tok in ("day", "/d", "daily")):
        amount = amount * Decimal("22")
    elif any(tok in hint for tok in ("week", "/wk")):
        amount = amount * Decimal("4.33")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def extract_salary_range(
    payload: dict[str, Any],
    clean_text: str,
) -> tuple[Decimal | None, Decimal | None]:
    """Extract normalized monthly (salary_min, salary_max) from salary fields or description."""
    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    candidates = [
        payload.get("salary"),
        criteria.get("Salary"),
        clean_text,
    ]

    range_pattern = re.compile(
        r"(?:RM|MYR|\$)\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*"
        r"(?:-|–|—|to)\s*"
        r"(?:RM|MYR|\$)?\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?"
        r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
        re.IGNORECASE,
    )
    single_pattern = re.compile(
        r"(up\s+to|from|starting\s+from|min(?:imum)?|max(?:imum)?)?\s*"
        r"(?:RM|MYR)\s*"
        r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?\s*(\+)?"
        r"(\s*(?:per\s+|/\s*)?(?:month|mo|mth|year|yr|annum|annually|hour|hr|day|week|p\.a\.))?",
        re.IGNORECASE,
    )

    for candidate in candidates:
        if not candidate:
            continue
        text = str(candidate)

        match = range_pattern.search(text)
        if match:
            low = _parse_salary_number(match.group(1), bool(match.group(2)))
            high = _parse_salary_number(match.group(3), bool(match.group(4)))
            period = match.group(5) or ""
            if low is not None and high is not None:
                low = _normalize_salary_period(low, period)
                high = _normalize_salary_period(high, period)
                if low > high:
                    low, high = high, low
                if Decimal("500") <= low <= Decimal("200000") and high <= Decimal("300000"):
                    return low, high

        single = single_pattern.search(text)
        if single:
            qualifier = (single.group(1) or "").lower()
            val = _parse_salary_number(single.group(2), bool(single.group(3)))
            plus = bool(single.group(4))
            period = single.group(5) or ""
            if val is not None:
                val = _normalize_salary_period(val, period)
                if Decimal("500") <= val <= Decimal("200000"):
                    if "up to" in qualifier or "max" in qualifier:
                        return None, val
                    if "from" in qualifier or "min" in qualifier or plus:
                        return val, None
                    return val, val

    return None, None


def normalize_seniority_level(
    title: str | None,
    payload: dict[str, Any],
    clean_text: str,
) -> str:
    """Normalize seniority level to standard buckets (Intern, Junior, Mid, Senior, Lead, Manager, Executive)."""
    clean_title = normalize_whitespace(title)

    title_rules: tuple[tuple[str, str], ...] = (
        ("Intern", r"\b(?:intern|internship|trainee|apprentice|protege|protégé)\b"),
        ("Executive", r"\b(?:cto|cio|ciso|vp|vice\s+president|chief\s+\w+\s+officer|director|head\s+of)\b"),
        ("Manager", r"\b(?:manager|mgr)\b"),
        ("Lead", r"\b(?:lead|principal|staff\s+engineer|architect|tech\s+lead|team\s+lead)\b"),
        ("Senior", r"\b(?:senior|sr\.?|specialist|expert)\b"),
        ("Junior", r"\b(?:junior|jr\.?|entry[- ]level|fresh\s+grad(?:uate)?|graduate|associate)\b"),
        ("Mid", r"\b(?:mid[- ]?level|intermediate|executive)\b"),
    )
    for level, pattern in title_rules:
        if clean_title and re.search(pattern, clean_title, re.IGNORECASE):
            return level[:30]

    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    raw_seniority = normalize_whitespace(str(criteria.get("Seniority level") or ""))
    if raw_seniority:
        lower = raw_seniority.lower()
        if "intern" in lower:
            return "Intern"
        if "entry" in lower or "associate" in lower:
            return "Junior"
        if "mid-senior" in lower or "mid" in lower:
            return "Mid"
        if "director" in lower or "executive" in lower:
            return "Executive"

    # Fallback: infer from years of experience mentioned in description
    exp_match = re.search(r"\b(\d{1,2})\s*(?:\+|to|-|–)?\s*(?:\d{1,2})?\s*years?\s+(?:of\s+)?experience\b", clean_text, re.IGNORECASE)
    if exp_match:
        years = int(exp_match.group(1))
        if years <= 2:
            return "Junior"
        if years <= 4:
            return "Mid"
        return "Senior"

    return "Mid"


def normalize_employment_type(
    title: str | None,
    payload: dict[str, Any],
) -> str:
    """Normalize employment type (Full-time, Part-time, Contract, Internship, Temporary, Freelance)."""
    criteria = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    raw_values = [
        payload.get("work_type"),
        criteria.get("Employment type"),
        criteria.get("Work type"),
        title,
    ]
    combined = normalize_whitespace(" ".join(str(v) for v in raw_values if v)).lower()

    if any(k in combined for k in ("intern", "trainee", "industrial training")):
        return "Internship"
    if "contract" in combined or "fixed term" in combined or "fixed-term" in combined:
        return "Contract"
    if "part-time" in combined or "part time" in combined:
        return "Part-time"
    if "temporary" in combined or "temp" in combined or "casual" in combined:
        return "Temporary"
    if "freelance" in combined or "gig" in combined:
        return "Freelance"
    if "full-time" in combined or "full time" in combined or "permanent" in combined:
        return "Full-time"
    return "Full-time"


def normalize_location(payload: dict[str, Any]) -> tuple[str, str]:
    """Map raw portal location metadata to canonical (city, region_group) for LOCATIONS."""
    work_arrangements = payload.get("work_arrangements") or []
    arrangements_text = " ".join(str(x).lower() for x in work_arrangements)

    gfj = payload.get("gfj_location") if isinstance(payload.get("gfj_location"), dict) else {}
    raw_location = normalize_whitespace(payload.get("location"))

    candidates: list[str] = []
    for key in ("suburb", "region", "state"):
        val = normalize_whitespace(gfj.get(key))
        if val:
            candidates.append(val)

    if raw_location:
        for part in re.split(r"[,/|•-]", raw_location):
            cleaned = normalize_whitespace(part)
            if cleaned and cleaned.lower() != "malaysia":
                candidates.append(cleaned)

    # First check exact city/suburb lookup
    for candidate in candidates:
        lower = candidate.lower()
        if lower in CITY_TO_LOCATION:
            city, region = CITY_TO_LOCATION[lower]
            return city[:60], region[:60]

    # Substring check against known Malaysian cities
    full_loc_lower = " ".join(candidates).lower()
    for city_key, (city, region) in CITY_TO_LOCATION.items():
        if len(city_key) >= 4 and re.search(rf"\b{re.escape(city_key)}\b", full_loc_lower):
            return city[:60], region[:60]

    # Check state aliases and map to region group
    for candidate in candidates:
        lower = candidate.lower()
        if lower in STATE_ALIASES:
            canonical_state = STATE_ALIASES[lower]
            region = STATE_TO_REGION_GROUP.get(canonical_state, canonical_state)
            city = canonical_state if canonical_state in ("Kuala Lumpur", "Putrajaya", "Labuan", "Remote") else "Unknown"
            return city[:60], region[:60]

    if "remote" in arrangements_text or "remote" in raw_location.lower():
        return "Remote", "Remote"

    if candidates:
        fallback_city = candidates[0][:60]
        fallback_state = candidates[1][:60] if len(candidates) > 1 else "Malaysia"
        return fallback_city, fallback_state

    return "Unknown", "Malaysia"


def parse_posted_date(
    payload: dict[str, Any],
    collected_date: date,
) -> date | None:
    """Parse posted_date from ISO listed_at or relative listed_text."""
    listed_at = payload.get("listed_at")
    if isinstance(listed_at, str) and listed_at.strip():
        iso_val = listed_at.strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(iso_val).date()
        except ValueError:
            pass

    listed_text = normalize_whitespace(str(payload.get("listed_text") or "")).lower()
    if not listed_text:
        return None

    if any(tok in listed_text for tok in ("just now", "today", "hour", "minute", "second")) or re.search(
        r"\b\d+\s*[hm]\s*ago\b", listed_text
    ):
        return collected_date
    if "yesterday" in listed_text:
        return collected_date - timedelta(days=1)

    rel_match = re.search(
        r"(\d+)\+?\s*(d|day|days|w|wk|week|weeks|mo|mth|month|months)",
        listed_text,
    )
    if rel_match:
        amount = int(rel_match.group(1))
        unit = rel_match.group(2)
        if unit.startswith("d"):
            return collected_date - timedelta(days=amount)
        if unit.startswith("w"):
            return collected_date - timedelta(weeks=amount)
        if unit.startswith("m"):
            return collected_date - timedelta(days=amount * 30)

    return None


def determine_is_active(payload: dict[str, Any], scraped_at: datetime | None) -> bool:
    """Determine whether the job posting was active at collection time."""
    if payload.get("is_expired") is True:
        return False

    status = str(payload.get("status") or "").strip().upper()
    if status in {"EXPIRED", "CLOSED", "INACTIVE", "REMOVED"}:
        return False

    expires_at = payload.get("expires_at")
    if isinstance(expires_at, str) and expires_at.strip():
        try:
            exp_dt = datetime.fromisoformat(expires_at.strip().replace("Z", "+00:00"))
            ref_dt = scraped_at or datetime.now(timezone.utc)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=timezone.utc)
            if exp_dt < ref_dt:
                return False
        except ValueError:
            pass

    return True


# ---------------------------------------------------------------------------
# 2.4 Load Structured Analytics
# ---------------------------------------------------------------------------


class AnalyticsLoader:
    """Handles dimension lookups/inserts and fact loading in PostgreSQL."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self._location_cache: dict[tuple[str, str], int] = {}
        self._role_cache: dict[str, int] = {}
        self._skill_cache: dict[str, int] = {}

    def get_or_create_location(self, city: str, state: str) -> int:
        key = (city[:60], state[:60])
        if key in self._location_cache:
            return self._location_cache[key]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT location_id
                FROM locations
                WHERE city = %s AND state = %s
                LIMIT 1;
                """,
                key,
            )
            row = cur.fetchone()
            if row:
                location_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO locations (city, state)
                    VALUES (%s, %s)
                    RETURNING location_id;
                    """,
                    key,
                )
                location_id = int(cur.fetchone()[0])

        self._location_cache[key] = location_id
        return location_id

    def get_or_create_role_category(self, role_category_name: str) -> int:
        name = role_category_name[:60]
        if name in self._role_cache:
            return self._role_cache[name]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT role_category_id
                FROM role_categories
                WHERE role_category_name = %s
                LIMIT 1;
                """,
                (name,),
            )
            row = cur.fetchone()
            if row:
                role_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO role_categories (role_category_name)
                    VALUES (%s)
                    RETURNING role_category_id;
                    """,
                    (name,),
                )
                role_id = int(cur.fetchone()[0])

        self._role_cache[name] = role_id
        return role_id

    def get_or_create_skill(self, skill: ExtractedSkill) -> int:
        if skill.skill_name in self._skill_cache:
            return self._skill_cache[skill.skill_name]

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT skill_id
                FROM skills
                WHERE skill_name = %s
                LIMIT 1;
                """,
                (skill.skill_name,),
            )
            row = cur.fetchone()
            if row:
                skill_id = int(row[0])
            else:
                cur.execute(
                    """
                    INSERT INTO skills (skill_name, skill_category, taxonomy_code)
                    VALUES (%s, %s, %s)
                    RETURNING skill_id;
                    """,
                    (skill.skill_name, skill.skill_category, skill.taxonomy_code),
                )
                skill_id = int(cur.fetchone()[0])

        self._skill_cache[skill.skill_name] = skill_id
        return skill_id

    def insert_posting_fact(
        self,
        *,
        raw_posting_id: int,
        role_category_id: int,
        location_id: int,
        job_title: str,
        seniority_level: str,
        employment_type: str,
        salary_min: Decimal | None,
        salary_max: Decimal | None,
        posted_date: date | None,
        collected_date: date,
        is_active: bool,
    ) -> int:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO postings_fact (
                    raw_posting_id,
                    role_category_id,
                    location_id,
                    job_title,
                    seniority_level,
                    employment_type,
                    salary_min,
                    salary_max,
                    posted_date,
                    collected_date,
                    is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING posting_id;
                """,
                (
                    raw_posting_id,
                    role_category_id,
                    location_id,
                    job_title[:200],
                    seniority_level[:30],
                    employment_type[:30],
                    salary_min,
                    salary_max,
                    posted_date,
                    collected_date,
                    is_active,
                ),
            )
            return int(cur.fetchone()[0])

    def update_existing_posting_status(
        self,
        posting_id: int,
        collected_date: date,
        is_active: bool,
    ) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE postings_fact
                SET collected_date = GREATEST(collected_date, %s),
                    is_active = %s
                WHERE posting_id = %s;
                """,
                (collected_date, is_active, posting_id),
            )

    def insert_posting_skills(
        self,
        posting_id: int,
        skills: list[ExtractedSkill],
    ) -> None:
        if not skills:
            return
        rows = [
            (
                posting_id,
                self.get_or_create_skill(skill),
                skill.confidence_score,
                skill.extraction_method,
            )
            for skill in skills
        ]
        with self.conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO posting_skills (
                    posting_id,
                    skill_id,
                    confidence_score,
                    extraction_method
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (posting_id, skill_id) DO UPDATE
                SET confidence_score = GREATEST(
                        COALESCE(posting_skills.confidence_score, 0),
                        EXCLUDED.confidence_score
                    ),
                    extraction_method = EXCLUDED.extraction_method;
                """,
                rows,
            )

    def mark_raw_processed(self, raw_posting_id: int) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE raw_postings
                SET processed = TRUE
                WHERE raw_posting_id = %s;
                """,
                (raw_posting_id,),
            )


# ---------------------------------------------------------------------------
# Main ETL orchestration
# ---------------------------------------------------------------------------


def process_raw_postings(dsn: str = DB_DSN) -> dict[str, int]:
    """Run sub-processes 2.1 through 2.4 over all unprocessed raw_postings records."""
    stats = {
        "fetched": 0,
        "loaded": 0,
        "duplicates_skipped": 0,
        "skills_linked": 0,
        "failed": 0,
    }

    extractor = SkillExtractor()

    with psycopg.connect(dsn) as conn:
        raw_records = fetch_unprocessed_raw_postings(conn)
        stats["fetched"] = len(raw_records)
        if not raw_records:
            logger.info("No unprocessed records found in raw_postings.")
            return stats

        existing_portal_map = get_existing_portal_posting_map(conn)
        loader = AnalyticsLoader(conn)

        for record in raw_records:
            raw_posting_id = record["raw_posting_id"]
            source = record["source"]
            source_posting_id = record["source_posting_id"]
            scraped_at: datetime | None = record["scraped_at"]
            payload: dict[str, Any] = record["raw_json"]

            collected_date = scraped_at.date() if isinstance(scraped_at, datetime) else date.today()
            is_active = determine_is_active(payload, scraped_at)
            portal_key = (source, source_posting_id) if source_posting_id else None

            try:
                # 2.1 Deduplicate by unique portal posting ID
                if portal_key and portal_key in existing_portal_map:
                    loader.update_existing_posting_status(
                        posting_id=existing_portal_map[portal_key],
                        collected_date=collected_date,
                        is_active=is_active,
                    )
                    loader.mark_raw_processed(raw_posting_id)
                    conn.commit()
                    stats["duplicates_skipped"] += 1
                    continue

                # 2.1 Clean HTML & boilerplate
                clean_text = build_clean_document_text(payload)
                job_title = normalize_whitespace(payload.get("title")) or "Untitled Position"

                # 2.2 Extract skills (Regex + spaCy NLP)
                extracted_skills = extractor.extract(clean_text)

                # 2.3 Normalize attributes & metadata
                role_category_name = map_role_category(job_title, payload)
                salary_min, salary_max = extract_salary_range(payload, clean_text)
                seniority_level = normalize_seniority_level(job_title, payload, clean_text)
                employment_type = normalize_employment_type(job_title, payload)
                city, state = normalize_location(payload)
                posted_date = parse_posted_date(payload, collected_date)

                # 2.4 Load dimensions, postings_fact, posting_skills, and flag processed
                location_id = loader.get_or_create_location(city, state)
                role_category_id = loader.get_or_create_role_category(role_category_name)
                posting_id = loader.insert_posting_fact(
                    raw_posting_id=raw_posting_id,
                    role_category_id=role_category_id,
                    location_id=location_id,
                    job_title=job_title,
                    seniority_level=seniority_level,
                    employment_type=employment_type,
                    salary_min=salary_min,
                    salary_max=salary_max,
                    posted_date=posted_date,
                    collected_date=collected_date,
                    is_active=is_active,
                )
                loader.insert_posting_skills(posting_id, extracted_skills)
                loader.mark_raw_processed(raw_posting_id)
                conn.commit()

                if portal_key:
                    existing_portal_map[portal_key] = posting_id

                stats["loaded"] += 1
                stats["skills_linked"] += len(extracted_skills)
            except Exception as exc:
                conn.rollback()
                stats["failed"] += 1
                logger.exception(
                    "Failed processing raw_posting_id=%s (%s:%s): %s",
                    raw_posting_id,
                    source,
                    source_posting_id,
                    exc,
                )

    logger.info(
        "Processing complete: fetched=%d loaded=%d duplicates_skipped=%d skills_linked=%d failed=%d",
        stats["fetched"],
        stats["loaded"],
        stats["duplicates_skipped"],
        stats["skills_linked"],
        stats["failed"],
    )
    return stats


if __name__ == "__main__":
    process_raw_postings()
