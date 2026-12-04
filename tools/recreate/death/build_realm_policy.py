"""Generate typed realm bindings and Papyrus predicates from the reviewed policy."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
POLICY_SCRIPT = "ElderSouls_Death_RealmPolicy"


def generate(output: Path) -> dict:
    policy = json.loads((HERE / "realm_policy.json").read_text(encoding="utf-8"))
    domains = policy["domains"]
    if not 0 < len(domains) < 128 or len(policy.get("recovery_owners", [])) >= 128 or policy["unproved_fallback"]["enabled"]:
        raise ValueError("Unsupported realm count or unreviewed fallback enabled")
    forms: list[dict] = []
    indices: dict[str, int] = {}

    def form(identity, kind):
        if identity not in indices:
            indices[identity] = len(forms)
            forms.append({"id": identity, "type": kind})
        elif forms[indices[identity]]["type"] != kind:
            raise ValueError(f"Conflicting types for {identity}")
        return f"(ESDeathNative.FormAt(Forms, {indices[identity]}) as {kind})"

    def stages(quest, values):
        return "(" + " || ".join(f"{quest}.GetStageDone({value})" for value in values) + ")"

    def window(row):
        predicates = []
        if row["quest"]:
            quest = form(row["quest"], "Quest")
            if row["require_running"]:
                predicates.append(quest + ".IsRunning()")
            if row["start_stages"]:
                predicates.append(stages(quest, row["start_stages"]))
        if row["ends"]:
            predicates.append("!" + stages(form(row["end_quest"], "Quest"), row["ends"]))
        if row["door"]:
            predicates.append(form(row["door"], "ObjectReference") + ".IsLocked()")
        return " && ".join(predicates) or "true"

    lines = [f"Scriptname {POLICY_SCRIPT} extends Quest", "", "FormList Property Forms Auto",
             "Bool[] suspendedOwners", "", "Event OnInit()", "    suspendedOwners = new Bool[128]", "EndEvent", "",
             "Int Function DomainCount()", f"    Return {len(domains)}", "EndFunction", ""]
    # Spatial tests run natively from plugins/elder-souls-death/src/RealmDomains.h, and pool reads go through
    # ESDeathNative.FormAt: both return without a frame wait, where each FormList.GetAt waits for the next frame.
    # The forms stay in the typed pool so GuardRecords still validates every reviewed identity.
    for domain in domains:
        for identity in domain["worlds"]:
            form(identity, "WorldSpace")
        for identity in domain["locations"]:
            form(identity, "Location")
        for identity in domain["cells"]:
            form(identity, "Cell")
    lines += ["Int Function DomainAt(ObjectReference place)",
              "    Int[] candidates = ESDeathNative.DomainsAt(place)",
              "    If candidates.Length > 0", "        Return candidates[0]", "    EndIf",
              "    Return -1", "EndFunction", "",
              "Int Function GuardDomainAt(ObjectReference place)",
              "    Int[] candidates = ESDeathNative.DomainsAt(place)",
              "    Int i = 0", "    While i < candidates.Length",
              "        If DomainBlocked(candidates[i])", "            Return candidates[i]", "        EndIf",
              "        i += 1", "    EndWhile",
              "    Return -1", "EndFunction", ""]
    lines += ["Bool Function DomainBlocked(Int domain)"]
    for index, domain in enumerate(domains):
        if domain["classification"] == "Returnable":
            predicate = "false"
        elif domain["classification"] == "Locked" or not domain["windows"]:
            predicate = "true"
        else:
            predicates = [window(dict(w, ends=[])) if w["residence_release"] else window(w) for w in domain["windows"]]
            predicate = " || ".join("(" + predicate + ")" for predicate in predicates)
        lines += [f"    If domain == {index}", f"        Return {predicate}", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "Bool Function ReleasedDomain(Int domain)"]
    # Released means the window actually ended. A quest that never started (an ordinary Reach arrest never starts
    # MS02) leaves the domain unblocked but not released, so its jail cells stay unsafe.
    for index, domain in enumerate(domains):
        if domain["allow_after_release"]:
            ended = " || ".join(stages(form(w["end_quest"], "Quest"), w["ends"]) for w in domain["windows"] if w["ends"])
            if not ended:
                raise ValueError(f"{domain['key']} allows release but no window has an end stage")
            lines += [f"    If domain == {index}", f"        Return ({ended}) && !DomainBlocked(domain)", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "Bool Function QuestRecoveryDomain(Int domain)"]
    for index, domain in enumerate(domains):
        if domain["quest_owned"]:
            lines += [f"    If domain == {index}", "        Return true", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "Bool Function AliasOwnsRecovery(Quest akOwner, Int aliasID, ObjectReference player)",
              "    If !akOwner.IsRunning()", "        Return false", "    EndIf",
              "    ReferenceAlias candidate = akOwner.GetAlias(aliasID) as ReferenceAlias",
              "    Return candidate && candidate.GetReference() == player", "EndFunction", "",
              "Bool Function IsRecoverySuspended(Quest akOwner)",
              "    If !suspendedOwners", "        Return false", "    EndIf"]
    for index, owner in enumerate(policy.get("recovery_owners", [])):
        lines += [f"    If akOwner == {form(owner['quest'], 'Quest')}",
                  f"        Return suspendedOwners[{index}]", "    EndIf"]
    lines += ["    Return false", "EndFunction", "",
              "Bool Function SetRecoverySuspended(Quest akOwner, Bool suspended)",
              "    If !suspendedOwners", "        suspendedOwners = new Bool[128]", "    EndIf"]
    for index, owner in enumerate(policy.get("recovery_owners", [])):
        lines += [f"    If akOwner == {form(owner['quest'], 'Quest')}",
                  f"        suspendedOwners[{index}] = suspended", "        Return true", "    EndIf"]
    lines += ['    Debug.Trace("[Elder Souls Death] Unknown recovery owner " + akOwner, 1)',
              "    Return false", "EndFunction", "", "Bool Function HasGlobalRecoveryOwner(ObjectReference player)"]
    for owner in policy.get("recovery_owners", []):
        quest = form(owner["quest"], "Quest")
        lines += [f"    If !IsRecoverySuspended({quest}) && AliasOwnsRecovery({quest}, {owner['alias']}, player)", "        Return true", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "Bool Function OwnsRecovery(ObjectReference player)",
              "    If HasGlobalRecoveryOwner(player)", "        Return true", "    EndIf",
              "    Int domain = DomainAt(player)"]
    for index, domain in enumerate(domains):
        if domain["quest_owned"]:
            quest = form(domain["owner_quest"], "Quest")
            lines += [f"    If domain == {index}",
                      f"        Return AliasOwnsRecovery({quest}, {domain['owner_alias']}, player)", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "Bool Function WorldFlagBlocked(WorldSpace world)"]
    for identity in policy["flag_allowlist"]:
        form(identity, "WorldSpace")
    lines += ["    Return ESDeathNative.IsWorldFastTravelBlocked(world)", "EndFunction", "",
              "Form Function DomainToken(Int domain)"]
    tokens = []
    for index, domain in enumerate(domains):
        identity = f"Elder Souls - Death.esp:{0xEB000 + index:06X}"
        tokens.append({"id": identity, "key": domain["key"]})
        lines += [f"    If domain == {index}", f"        Return {form(identity, 'FormList')}", "    EndIf"]
    lines += ["    Return None", "EndFunction", "", "Int Function EntryWarningDomain(ObjectReference destination)",
              "    Int domain = DomainAt(destination)", "    If QuestRecoveryDomain(domain)",
              "        Return domain", "    EndIf", "    Return GuardDomainAt(destination)", "EndFunction", "",
              "Int Function CheckpointDomain(ObjectReference source)"]
    checkpoints = []
    for index, domain in enumerate(domains):
        checkpoint = domain["checkpoint"]
        if not checkpoint or not checkpoint["enabled"]:
            continue
        verified = all(checkpoint[key] for key in ("navmesh_verified", "entry_side_verified", "before_boss_verified"))
        # Local IDs belong to Death, not to the arrival marker's origin plugin.
        identity = f"Elder Souls - Death.esp:{0xEA500 + len(checkpoints):06X}"
        flame_id = f"Elder Souls - Death.esp:{0xEA600 + len(checkpoints):06X}"
        checkpoints.append(dict(checkpoint, domain=index, id=identity, flame_id=flame_id, verified=verified))
        form(checkpoint["reference"], "ObjectReference")
        form(checkpoint["cell"], "Cell")
        lines += [f"    If source == {form(identity, 'ObjectReference')}", f"        Return {index}", "    EndIf"]
    lines += ["    Return -1", "EndFunction", "", "Bool Function CheckpointVerified(Int domain)"]
    for checkpoint in checkpoints:
        lines += [f"    If domain == {checkpoint['domain']}", f"        Return {str(checkpoint['verified']).lower()}", "    EndIf"]
    lines += ["    Return false", "EndFunction", "", "ObjectReference Function CheckpointReference(Int domain)"]
    for checkpoint in checkpoints:
        lines += [f"    If domain == {checkpoint['domain']}", f"        Return {form(checkpoint['id'], 'ObjectReference')}", "    EndIf"]
    lines += ["    Return None", "EndFunction", "", "ObjectReference Function CheckpointFlame(ObjectReference source)"]
    for checkpoint in checkpoints:
        lines += [f"    If source == {form(checkpoint['id'], 'ObjectReference')}",
                  f"        Return {form(checkpoint['flame_id'], 'ObjectReference')}", "    EndIf"]
    lines += ["    Return None", "EndFunction", ""]
    output.mkdir(parents=True, exist_ok=True)
    source = output / (POLICY_SCRIPT + ".psc")
    source.write_text("\n".join(lines), encoding="utf-8")
    owners = list(policy.get("recovery_owners", [])) + [
        {"key": domain["key"], "quest": domain["owner_quest"], "alias": domain["owner_alias"]}
        for domain in domains if domain["quest_owned"]]
    result = {"forms": forms, "tokens": tokens, "owners": owners, "checkpoints": checkpoints, "domains": len(domains),
              "policy": str(HERE / "realm_policy.json"), "source": str(source)}
    (output / "realm-records.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
