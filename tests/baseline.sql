-- Um estado correto, com tudo gravado há 2 minutos: nenhuma regra quebra.
TRUNCATE command.payment, ledger.account, ledger.reservation, ledger.entry, query.account,
    spi_sim.statement;
INSERT INTO ledger.account VALUES ('acc-1', 98950, 500, 3);
INSERT INTO ledger.entry VALUES
    ('fund-1', 'acc-1', NULL, 100000, now() - interval '2 min'),
    ('fund-1', 'internal:funding', NULL, -100000, now() - interval '2 min'),
    ('settle-pay-1', 'acc-1', 'pay-1', -1050, now() - interval '2 min'),
    ('settle-pay-1', 'internal:spi', 'pay-1', 1050, now() - interval '2 min');
INSERT INTO ledger.reservation VALUES
    ('pay-1', 'acc-1', 1050, 'SETTLED', now() - interval '2 min', now() - interval '2 min'),
    ('pay-2', 'acc-1', 500, 'OPEN', now() - interval '2 min', NULL);
INSERT INTO command.payment VALUES
    ('pay-1', 'E1234567820261214153000abcdefghij1', 'SETTLED', now() - interval '2 min'),
    ('pay-2', 'E1234567820261214153000abcdefghij2', 'SENT', now() - interval '2 min');
INSERT INTO spi_sim.statement VALUES
    ('E1234567820261214153000abcdefghij1', 1050, now() - interval '2 min');
INSERT INTO query.account VALUES ('acc-1', 3, 98950, 98450);
