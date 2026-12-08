"""Wire each guide's actions through the same transactional operator interface."""
from . import audiences, decisions, desk, index, languages, releases


def configure(db):
    releases.configure(db)
    audiences.configure(db)
    index.configure(db)
    desk.configure(db)
    languages.configure(db)


def stage(db, data):
    return releases.stage(db, data, decisions.validate, index.write)


ACTIONS = {
    "open-evidence-shelf": releases.create,
    "advance-evidence-clock": releases.advance,
    "stage-caption-guide-layouts": stage,
    "publish-caption-guide-layouts": releases.publish,
    "register-audience": audiences.grant,
    "revoke-audience": audiences.revoke,
    "show-audience": audiences.inspect,
    "check-audience-export": audiences.check_export,
    "review-audience-transfer": audiences.review_transfer,
    "reader-epoch-history": audiences.replay_summary,
    "compare-audience-epoch": audiences.profile_change,
    "find-caption-control-playbook": index.answer,
    "verify-reference": index.verify,
    "recheck-proof-set": index.compare_proof_set,
    "compare-evidence-questions": index.compare,
    "explain-retrieved-excerpts": index.explain,
    "open-caption-layout-file": desk.open_file,
    "refine-evidence-question": desk.follow,
    "read-current-evidence": desk.reread,
    "list-evidence-turns": desk.recent_turns,
    "prepare-evidence-copy": desk.prepare,
    "issue-evidence-copy": desk.issue,
    "withdraw-evidence-copy": desk.withdraw,
    # Per-language edition enablement and readback.
    "register-caption-languages": languages.register_roster,
    "list-caption-languages": languages.list_rollouts,
    "show-caption-language": languages.show,
    "check-caption-language-pack": languages.inspect_pack,
    "plan-caption-language-rollout": languages.plan_bulk,
    "enable-caption-language": languages.enable,
    "enable-caption-languages": languages.enable_bulk,
    # Short aliases for operators and alternate callers; same transactional
    # handlers and contracts as the canonical names above.
    "register-languages": languages.register_roster,
    "language-readback": languages.list_rollouts,
    "caption-language-readback": languages.list_rollouts,
    "list-caption-language-rollouts": languages.list_rollouts,
    "read-caption-languages": languages.list_rollouts,
    "get-caption-languages": languages.list_rollouts,
    "read-caption-language": languages.show,
    "get-caption-language": languages.show,
    "caption-language-status": languages.show,
    "inspect-caption-language-pack": languages.inspect_pack,
    "enable-language": languages.enable,
    "enable-caption-locale": languages.enable,
    "activate-caption-language": languages.enable,
    "switch-caption-language": languages.enable,
    "set-caption-language-edition": languages.enable,
    "enable-languages": languages.enable_bulk,
    "activate-caption-languages": languages.enable_bulk,
    "plan-language-rollout": languages.plan_bulk,
}

REPLAY_ACTIONS = set()
