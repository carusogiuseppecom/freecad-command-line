"""Persistent, disjoint selection sets, independent of FreeCAD model containers."""

from contextlib import contextmanager


_GROUP_TYPE = "FreeCADCommandLine.SelectionGroup.1"
_MEMBERS_TYPE = "App::PropertyLinkListHidden"


def is_group(obj):
    """Recognize our metadata records after rename, reload or undo."""
    try:
        return (
            getattr(obj, "TypeId", None) == "App::FeaturePython"
            and bool(obj.Name)
            and getattr(obj, "CadLineGroupType", None) == _GROUP_TYPE
            and "Members" in obj.PropertiesList
            and obj.getTypeIdOfProperty("Members") == _MEMBERS_TYPE
        )
    except ReferenceError:
        return False


def _document(obj):
    try:
        # Undo can retain a detached object with a Document but no internal name.
        return obj.Document if getattr(obj, "Name", None) else None
    except ReferenceError:
        return None  # FreeCAD invalidates Python wrappers when a member is deleted.


def _membership_index(document):
    index = {}
    for group in document.findObjects("App::FeaturePython"):
        if is_group(group):
            for member in group.Members:
                index.setdefault(member, []).append(group)
    return index


def groups_for(obj):
    """Return records directly containing this object or the selected record itself."""
    document = _document(obj)
    if document is None:
        return []
    if is_group(obj):
        return [obj]
    return _membership_index(document).get(obj, [])


def expand(objects):
    """Expand each directly picked member/record once and retain ungrouped objects."""
    expanded = {}
    indices = {}
    seen_groups = set()
    for obj in objects:
        document = _document(obj)
        if document is None:
            continue
        if is_group(obj):
            groups = [obj]
        else:
            if document.Name not in indices:
                indices[document.Name] = _membership_index(document)
            groups = indices[document.Name].get(obj, [])
            if not groups:
                expanded[obj] = None
        for group in groups:
            if group not in seen_groups:
                expanded.update(dict.fromkeys(group.Members))
                seen_groups.add(group)
    return list(expanded)


def _resolve(document, objects):
    index = _membership_index(document)
    groups = {}
    loose = {}
    for obj in objects:
        if _document(obj) != document:
            raise ValueError("Seleziona oggetti esistenti nello stesso documento.")
        if is_group(obj):
            groups[obj] = None
        elif obj in index:
            groups.update(dict.fromkeys(index[obj]))
        else:
            loose[obj] = None
    return list(groups), list(loose)


@contextmanager
def _transaction(document, name):
    document.openTransaction(name)
    try:
        yield
    except Exception:
        document.abortTransaction()
        raise
    else:
        document.commitTransaction()


def create_group(document, objects):
    """Create a set or merge the picked sets and loose objects into the first set."""
    existing, loose = _resolve(document, objects)
    if len(existing) == 1 and not loose:
        return existing[0]
    members = list(dict.fromkeys(member for group in existing for member in group.Members))
    members.extend(loose)
    if len(members) < 2:
        raise ValueError("Seleziona almeno due oggetti distinti da raggruppare.")
    with _transaction(document, "GROUP"):
        if existing:
            group = existing[0]
        else:
            group = document.addObject("App::FeaturePython", "CadLineGroup")
            group.Label = "Gruppo di selezione"
            group.addProperty("App::PropertyString", "CadLineGroupType", "Selezione",
                              read_only=True, hidden=True, locked=True)
            group.CadLineGroupType = _GROUP_TYPE
            # Hidden-scope links persist and track deletions without becoming model dependencies.
            group.addProperty(_MEMBERS_TYPE, "Members", "Selezione",
                              "Oggetti del gruppo di selezione", read_only=True, locked=True)
        group.Members = members
        for redundant in existing[1:]:
            document.removeObject(redundant.Name)
    return group


def ungroup(document, objects):
    """Remove only the picked groups' metadata and return their surviving members."""
    groups, _ = _resolve(document, objects)
    if not groups:
        raise ValueError("Seleziona un gruppo o almeno uno dei suoi membri.")
    members = list(dict.fromkeys(member for group in groups for member in group.Members))
    with _transaction(document, "UNGROUP"):
        for group in groups:
            document.removeObject(group.Name)
    return members
