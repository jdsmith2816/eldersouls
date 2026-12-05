Scriptname ESMonsterSweep extends Quest

Actor[] Subjects
Int[] Hits
Int[] Casts
Form[] ExpectedSpells
Int[] AllCasts

Function BeginBatch()
    Subjects = new Actor[6]
    Hits = new Int[6]
    Casts = new Int[6]
    AllCasts = new Int[6]
    ExpectedSpells = new Form[6]
    (GetAlias(0) as ReferenceAlias).ForceRefTo(Game.GetPlayer())
EndFunction

Function Bind(Int slot, Actor subject)
    Subjects[slot] = subject
    (GetAlias(slot + 1) as ReferenceAlias).ForceRefTo(subject)
EndFunction

Function WatchSpell(Int slot, Form expected)
    ExpectedSpells[slot] = expected
    Casts[slot] = 0
EndFunction

Function RecordHit(ObjectReference aggressor)
    Int slot = 0
    While slot < 6
        If Subjects[slot] && Subjects[slot] == aggressor
            Hits[slot] = Hits[slot] + 1
        EndIf
        slot += 1
    EndWhile
EndFunction

Function RecordCast(Int slot, Form source)
    If Subjects[slot]
        AllCasts[slot] = AllCasts[slot] + 1
        If source == ExpectedSpells[slot]
            Casts[slot] = Casts[slot] + 1
        EndIf
        Debug.Trace("[ESMonsterSweep] slot=" + slot + " actor=" + Subjects[slot] + " spell=" + source)
    EndIf
EndFunction

Int Function GetHits(Int slot)
    Return Hits[slot]
EndFunction

Int Function GetCasts(Int slot)
    Return Casts[slot]
EndFunction

Int Function GetAllCasts(Int slot)
    Return AllCasts[slot]
EndFunction

Bool Function Bound(Int slot, Actor subject)
    Return Subjects[slot] == subject && (GetAlias(slot + 1) as ReferenceAlias).GetReference() == subject
EndFunction

Float[] Function Pose(Int slot, String node, Bool useWorld)
    Actor subject = Subjects[slot]
    If !NetImmerse.HasNode(subject, node, False)
        Return None
    EndIf
    Float[] rotation = new Float[9]
    Bool found
    If useWorld
        found = NetImmerse.GetNodeWorldRotationMatrix(subject, node, rotation, False)
    Else
        found = NetImmerse.GetNodeLocalRotationMatrix(subject, node, rotation, False)
    EndIf
    If !found
        Return None
    EndIf
    Float[] result = new Float[12]
    Int index = 0
    While index < 9
        result[index] = rotation[index]
        index += 1
    EndWhile
    If useWorld
        result[9] = NetImmerse.GetNodeWorldPositionX(subject, node, False)
        result[10] = NetImmerse.GetNodeWorldPositionY(subject, node, False)
        result[11] = NetImmerse.GetNodeWorldPositionZ(subject, node, False)
    Else
        result[9] = NetImmerse.GetNodeLocalPositionX(subject, node, False)
        result[10] = NetImmerse.GetNodeLocalPositionY(subject, node, False)
        result[11] = NetImmerse.GetNodeLocalPositionZ(subject, node, False)
    EndIf
    Return result
EndFunction
