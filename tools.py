"""Tool implementations for the triage agent (v1, deliberately naive)."""
import json, os

DATA = os.path.join(os.path.dirname(__file__), "data", "issues.json")


def _load():
    with open(DATA) as f:
        return json.load(f)


def _save(db):
    with open(DATA, "w") as f:
        json.dump(db, f, indent=1)


def search_issues(query, limit=8):
    """v1: matches on any word and returns the FULL body plus every comment."""
    db = _load()
    words = [w for w in query.lower().split() if len(w) > 2]
    hits = []
    for issue in db["issues"]:
        blob = (issue["title"] + " " + issue["body"] + " " + issue["area"]).lower()
        if any(w in blob for w in words):
            hits.append(issue)          # full record, no projection, no truncation
    return {"count": len(hits), "results": hits[:limit]}


def get_issue(issue_id):
    db = _load()
    for issue in db["issues"]:
        if issue["id"].lower() == str(issue_id).lower():
            return issue
    return {"error": f"no issue {issue_id}"}


def add_label(issue_id, label):
    db = _load()
    for issue in db["issues"]:
        if issue["id"].lower() == str(issue_id).lower():
            if label not in issue["labels"]:
                issue["labels"].append(label)
            _save(db)
            return {"ok": True, "id": issue["id"], "labels": issue["labels"]}
    return {"error": f"no issue {issue_id}"}


def post_comment(issue_id, text):
    db = _load()
    for issue in db["issues"]:
        if issue["id"].lower() == str(issue_id).lower():
            issue["comments"].append({"author": "triage-agent", "text": text})
            _save(db)
            return {"ok": True, "id": issue["id"]}
    return {"error": f"no issue {issue_id}"}


TOOL_IMPL = {
    "search_issues": search_issues,
    "get_issue": get_issue,
    "add_label": add_label,
    "post_comment": post_comment,
}

TOOL_SCHEMA = [
    {"type": "function", "function": {
        "name": "search_issues",
        "description": "Search the issue tracker. Returns matching issues.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "get_issue",
        "description": "Fetch one issue by id.",
        "parameters": {"type": "object", "properties": {"issue_id": {"type": "string"}},
                       "required": ["issue_id"]}}},
    {"type": "function", "function": {
        "name": "add_label",
        "description": "Add a label to an issue.",
        "parameters": {"type": "object", "properties": {
            "issue_id": {"type": "string"}, "label": {"type": "string"}},
            "required": ["issue_id", "label"]}}},
    {"type": "function", "function": {
        "name": "post_comment",
        "description": "Post a triage comment on an issue.",
        "parameters": {"type": "object", "properties": {
            "issue_id": {"type": "string"}, "text": {"type": "string"}},
            "required": ["issue_id", "text"]}}},
]


# ---- v2 additions: compact projections so tool results stop flooding the prompt ----
def search_issues_compact(query, limit=3):
    db = _load()
    words = [w for w in query.lower().split() if len(w) > 2]
    hits = []
    for issue in db["issues"]:
        blob = (issue["title"] + " " + issue["body"] + " " + issue["area"]).lower()
        if any(w in blob for w in words):
            hits.append({"id": issue["id"], "title": issue["title"],
                         "status": issue["status"], "labels": issue["labels"],
                         "body": issue["body"][:160]})
    return {"count": len(hits), "results": hits[:limit]}


def get_issue_compact(issue_id):
    issue = get_issue(issue_id)
    if "error" in issue:
        return issue
    return {"id": issue["id"], "title": issue["title"], "status": issue["status"],
            "labels": issue["labels"], "body": issue["body"][:240],
            "comments": [c["text"][:120] for c in issue["comments"][-2:]]}
