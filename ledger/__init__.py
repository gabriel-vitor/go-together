"""
Ledger distribuído do consórcio VAIJUNTO (Problema 3).

Implementação própria de blockchain permissionada: um nó por empresa, blocos
encadeados por hash, transações assinadas (Ed25519) e consenso por quórum de
validadores. A própria cadeia é a persistência (não há banco de dados): saldos,
compromissos (escrow) e reputação são SEMPRE derivados da reaplicação das
transações, nunca armazenados como verdade à parte.
"""
