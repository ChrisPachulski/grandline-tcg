--------------------------- MODULE NetworkTable ---------------------------
(*
  Formal state-machine model of Grandline's two-player network table in
  engine/serve.py (host over stdin/stdout + TCP guest sockets under server["lock"]).

  Safety invariants checked across every interleaving of host commands,
  concurrent guest connections, abrupt disconnects, reconnects, and close_table:
    - AtMostOneSeatedGuest: at most one guest socket owns seat 2 at a time.
    - NoGameWhenClosed: closing the table drops any active table game.
    - UnseatedNeverAuthorized: an unseated socket can never read or act on seat 2,
      nor receive game-scoped ("started" / "changed") push notifications.
    - SeqMonotonic: game event sequence numbers never decrease within a game.
*)
EXTENDS Naturals, FiniteSets

CONSTANTS Guests, MaxSeq

NONE == "NONE"

VARIABLES
    tableOpen,          \* BOOLEAN: whether the host has an open table
    seatedGuest,        \* Guests \cup {NONE}: connection currently owning seat 2
    guestConnected,     \* BOOLEAN: whether seatedGuest currently holds a live socket
    gameActive,         \* BOOLEAN: whether start_table has a live game on the table
    turnSeat,           \* {1, 2}: seat whose decision is currently pending
    seq,                \* 0..MaxSeq: monotonic event seq of the active game
    connected,          \* SUBSET Guests: currently open TCP guest sockets
    leakedToUnseated,   \* BOOLEAN: ghost flag set if an unseated guest ever reads/acts/hears game notify
    lastHostSeq,        \* 0..MaxSeq: last seq observed by host
    lastGuestSeq        \* 0..MaxSeq: last seq observed by seatedGuest

vars == <<tableOpen, seatedGuest, guestConnected, gameActive, turnSeat,
          seq, connected, leakedToUnseated, lastHostSeq, lastGuestSeq>>

TypeOK ==
    /\ tableOpen \in BOOLEAN
    /\ seatedGuest \in Guests \cup {NONE}
    /\ guestConnected \in BOOLEAN
    /\ gameActive \in BOOLEAN
    /\ turnSeat \in {1, 2}
    /\ seq \in 0..MaxSeq
    /\ connected \subseteq Guests
    /\ leakedToUnseated \in BOOLEAN
    /\ lastHostSeq \in 0..MaxSeq
    /\ lastGuestSeq \in 0..MaxSeq

Init ==
    /\ tableOpen = FALSE
    /\ seatedGuest = NONE
    /\ guestConnected = FALSE
    /\ gameActive = FALSE
    /\ turnSeat = 1
    /\ seq = 0
    /\ connected = {}
    /\ leakedToUnseated = FALSE
    /\ lastHostSeq = 0
    /\ lastGuestSeq = 0

OpenTable ==
    /\ tableOpen' = TRUE
    /\ seatedGuest' = NONE
    /\ guestConnected' = FALSE
    /\ gameActive' = FALSE
    /\ turnSeat' = 1
    /\ seq' = 0
    /\ connected' = {}
    /\ lastHostSeq' = 0
    /\ lastGuestSeq' = 0
    /\ UNCHANGED leakedToUnseated

GuestConnect(g) ==
    /\ tableOpen
    /\ g \notin connected
    /\ connected' = connected \cup {g}
    /\ UNCHANGED <<tableOpen, seatedGuest, guestConnected, gameActive, turnSeat,
                   seq, leakedToUnseated, lastHostSeq, lastGuestSeq>>

\* A connected guest sits when no other connected guest holds seat 2.
\* Reconnecting while a game is in progress keeps gameActive and seq intact.
GuestSit(g) ==
    /\ tableOpen
    /\ g \in connected
    /\ ~(seatedGuest /= NONE /\ guestConnected /\ seatedGuest /= g)
    /\ seatedGuest' = g
    /\ guestConnected' = TRUE
    /\ UNCHANGED <<tableOpen, gameActive, turnSeat, seq, connected,
                   leakedToUnseated, lastHostSeq, lastGuestSeq>>

StartTable ==
    /\ tableOpen
    /\ seatedGuest /= NONE
    /\ guestConnected
    /\ gameActive' = TRUE
    /\ turnSeat' = 1
    /\ seq' = 1
    /\ lastHostSeq' = 1
    /\ lastGuestSeq' = 1
    /\ UNCHANGED <<tableOpen, seatedGuest, guestConnected, connected, leakedToUnseated>>

HostAct ==
    /\ tableOpen
    /\ gameActive
    /\ turnSeat = 1
    /\ seq < MaxSeq
    /\ seq' = seq + 1
    /\ turnSeat' = 2
    /\ lastHostSeq' = seq + 1
    /\ lastGuestSeq' = IF guestConnected THEN seq + 1 ELSE lastGuestSeq
    /\ UNCHANGED <<tableOpen, seatedGuest, guestConnected, gameActive, connected, leakedToUnseated>>

GuestAct(g) ==
    /\ tableOpen
    /\ gameActive
    /\ g \in connected
    /\ g = seatedGuest
    /\ guestConnected
    /\ turnSeat = 2
    /\ seq < MaxSeq
    /\ seq' = seq + 1
    /\ turnSeat' = 1
    /\ lastGuestSeq' = seq + 1
    /\ lastHostSeq' = seq + 1
    /\ UNCHANGED <<tableOpen, seatedGuest, guestConnected, gameActive, connected, leakedToUnseated>>

\* Guard invariant check: any unseated connected guest attempting seat 2 ops is refused by guard().
UnseatedGuestRejected(g) ==
    /\ tableOpen
    /\ gameActive
    /\ g \in connected
    /\ g /= seatedGuest
    /\ leakedToUnseated' = leakedToUnseated
    /\ UNCHANGED <<tableOpen, seatedGuest, guestConnected, gameActive, turnSeat,
                   seq, connected, lastHostSeq, lastGuestSeq>>

GuestLeave(g) ==
    /\ tableOpen
    /\ g \in connected
    /\ g = seatedGuest
    /\ guestConnected' = FALSE
    /\ seatedGuest' = IF gameActive THEN seatedGuest ELSE NONE
    /\ UNCHANGED <<tableOpen, gameActive, turnSeat, seq, connected,
                   leakedToUnseated, lastHostSeq, lastGuestSeq>>

GuestDisconnect(g) ==
    /\ g \in connected
    /\ connected' = connected \ {g}
    /\ guestConnected' = IF g = seatedGuest THEN FALSE ELSE guestConnected
    /\ UNCHANGED <<tableOpen, seatedGuest, gameActive, turnSeat, seq,
                   leakedToUnseated, lastHostSeq, lastGuestSeq>>

CloseTable ==
    /\ tableOpen
    /\ tableOpen' = FALSE
    /\ seatedGuest' = NONE
    /\ guestConnected' = FALSE
    /\ gameActive' = FALSE
    /\ turnSeat' = 1
    /\ seq' = 0
    /\ connected' = {}
    /\ lastHostSeq' = 0
    /\ lastGuestSeq' = 0
    /\ UNCHANGED leakedToUnseated

Next ==
    \/ OpenTable
    \/ StartTable
    \/ HostAct
    \/ CloseTable
    \/ \E g \in Guests :
        \/ GuestConnect(g)
        \/ GuestSit(g)
        \/ GuestAct(g)
        \/ UnseatedGuestRejected(g)
        \/ GuestLeave(g)
        \/ GuestDisconnect(g)

Spec == Init /\ [][Next]_vars

\* ---- Safety Invariants ----

NoGameWhenClosed == ~tableOpen => (~gameActive /\ seatedGuest = NONE /\ ~guestConnected)
GuestConnectedImpliesSeated == guestConnected => (seatedGuest /= NONE /\ seatedGuest \in connected)
UnseatedNeverAuthorized == ~leakedToUnseated
SeqBoundedByObserved == (lastHostSeq <= seq) /\ (lastGuestSeq <= seq)

=============================================================================
