-- Esquema mínimo plausível das tabelas dos outros serviços, só com as colunas que as regras
-- leem. ledger e spi_sim seguem o rascunho das migrações da onda 1; command e query são
-- suposição. Conferir na integração (onda 2). Sem CHECK: o teste precisa gravar a quebra.
SET ROLE pay_command;
CREATE TABLE command.payment (
    payment_id text PRIMARY KEY,
    end_to_end_id text NOT NULL,
    status text NOT NULL,
    updated_at timestamptz NOT NULL
);
SET ROLE pay_ledger;
CREATE TABLE ledger.account (
    id text PRIMARY KEY,
    posted_cents bigint NOT NULL,
    reserved_cents bigint NOT NULL,
    version bigint NOT NULL
);
CREATE TABLE ledger.reservation (
    payment_id text PRIMARY KEY,
    account_id text NOT NULL,
    amount_cents bigint NOT NULL,
    state text NOT NULL,
    created_at timestamptz NOT NULL,
    finished_at timestamptz
);
-- Positivo põe na conta. Contas internas ("internal:...") não têm linha em account.
CREATE TABLE ledger.entry (
    transaction_id text NOT NULL,
    account_id text NOT NULL,
    payment_id text,
    amount_cents bigint NOT NULL,
    booked_at timestamptz NOT NULL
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
    amount_cents bigint NOT NULL,
    settled_at timestamptz NOT NULL
);
RESET ROLE;
