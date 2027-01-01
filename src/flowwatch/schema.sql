CREATE TABLE IF NOT EXISTS revisoes (
    kind VARCHAR NOT NULL,
    mes VARCHAR NOT NULL,
    versao INTEGER NOT NULL,
    arquivo VARCHAR NOT NULL,
    sha256 VARCHAR NOT NULL,
    bytes BIGINT NOT NULL,
    linhas BIGINT NOT NULL,
    cobertura VARCHAR NOT NULL,
    cliente_id VARCHAR,
    servidor_id VARCHAR,
    PRIMARY KEY (kind, mes, versao)
);

-- A reimportação de uma edição antiga não rebaixa a publicação corrente.
CREATE OR REPLACE VIEW fontes_ativas AS
SELECT * FROM revisoes
QUALIFY versao = max(versao) OVER (PARTITION BY kind, mes);

CREATE TABLE IF NOT EXISTS historico_funil (
    mes VARCHAR NOT NULL,
    fluxo VARCHAR NOT NULL,
    cliente_id VARCHAR NOT NULL,
    cliente VARCHAR,
    servidor_id VARCHAR NOT NULL,
    servidor VARCHAR,
    ordem_da_etapa INTEGER NOT NULL,
    etapa VARCHAR NOT NULL,
    nome_da_etapa VARCHAR NOT NULL,
    papel VARCHAR NOT NULL,
    base VARCHAR NOT NULL,
    requisicoes BIGINT NOT NULL,
    versao INTEGER NOT NULL,
    PRIMARY KEY (versao, mes, fluxo, cliente_id, servidor_id, etapa)
);

CREATE OR REPLACE VIEW funil AS
SELECT h.* FROM historico_funil h
JOIN fontes_ativas f USING (mes, versao)
WHERE f.kind = 'funil';

-- A chave aparente das chamadas pode se repetir na mesma edição.
CREATE TABLE IF NOT EXISTS historico_chamadas (
    data DATE NOT NULL,
    base VARCHAR NOT NULL,
    cliente_id VARCHAR NOT NULL,
    cliente VARCHAR,
    servidor_id VARCHAR NOT NULL,
    servidor VARCHAR,
    endpoint VARCHAR NOT NULL,
    desfecho VARCHAR NOT NULL,
    classe_de_erro VARCHAR,
    chamadas BIGINT NOT NULL,
    versao INTEGER NOT NULL
);

CREATE OR REPLACE VIEW chamadas AS
SELECT h.* FROM historico_chamadas h
JOIN fontes_ativas f ON f.mes = strftime(h.data, '%Y-%m') AND f.versao = h.versao
WHERE f.kind = 'chamadas';
