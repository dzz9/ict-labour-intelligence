from __future__ import annotations

import re
from typing import Any

from processing.whitespace import normalize_whitespace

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
