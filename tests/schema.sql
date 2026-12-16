-- Tabelas dos outros serviços, só as que as regras leem, com os nomes das migrações reais:
-- pay-ledger-ms ce6b8b3, pay-command-ms d126b9e, pay-spi-sim e pay-query-ms (V1). Sem CHECK nem
-- chave estrangeira: o teste precisa gravar a quebra.
SET ROLE pay_command;
CREATE TABLE command.payments (
    id uuid PRIMARY KEY,
    end_to_end_id text NOT NULL,
    status text NOT NULL,
    step text NOT NULL,
    -- Migração 00003 do pay-command-ms (confirmada pelo agente, push pendente): muda a cada
    -- status ou step; num SETTLED, é a hora da liquidação. A regra 5 depende dela.
    updated_at timestamptz NOT NULL
);
SET ROLE pay_ledger;
CREATE TABLE ledger.account (
    id text PRIMARY KEY,
    closed boolean NOT NULL DEFAULT false,
    posted_cents bigint NOT NULL DEFAULT 0,
    reserved_cents bigint NOT NULL DEFAULT 0,
    version bigint NOT NULL DEFAULT 0
);
CREATE TABLE ledger.reservation (
    payment_id text PRIMARY KEY,
    account_id text NOT NULL,
    amount_cents bigint NOT NULL,
    state text NOT NULL DEFAULT 'OPEN',
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
-- Positivo põe na conta. Contas internas ("internal:...") não têm linha em account.
CREATE TABLE ledger.entry (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id text NOT NULL,
    account_id text NOT NULL,
    payment_id text,
    amount_cents bigint NOT NULL,
    booked_at timestamptz NOT NULL DEFAULT now()
);
SET ROLE pay_query;
CREATE TABLE query.account (
    account_id text PRIMARY KEY,
    version bigint NOT NULL,
    posted_cents bigint NOT NULL,
    available_cents bigint NOT NULL
);
SET ROLE pay_spi_sim;
CREATE TABLE spi_sim.statement (
    end_to_end_id text PRIMARY KEY,
    ispb text NOT NULL,
    amount_cents bigint NOT NULL,
    settled_at timestamptz NOT NULL
);
RESET ROLE;
