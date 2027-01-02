CREATE TABLE IF NOT EXISTS revisoes_integrais (
    kind VARCHAR NOT NULL,
    mes VARCHAR NOT NULL,
    versao INTEGER NOT NULL,
    arquivo VARCHAR NOT NULL,
    sha256 VARCHAR NOT NULL,
    bytes BIGINT NOT NULL,
    linhas BIGINT NOT NULL,
    origem VARCHAR NOT NULL,
    coletado_em VARCHAR,
    gerado_em VARCHAR NOT NULL,
    apurado_em VARCHAR NOT NULL,
    dados_ate VARCHAR NOT NULL,
    sha256_csv VARCHAR NOT NULL,
    sha256_parquet VARCHAR NOT NULL,
    bronze VARCHAR NOT NULL,
    dicionario VARCHAR NOT NULL,
    parquet VARCHAR NOT NULL,
    recebido_em TIMESTAMPTZ DEFAULT current_timestamp,
    PRIMARY KEY (kind, mes, versao)
);

CREATE TABLE IF NOT EXISTS indicadores_revisao (
    kind VARCHAR NOT NULL,
    mes VARCHAR NOT NULL,
    versao INTEGER NOT NULL,
    sha256 VARCHAR NOT NULL,
    pagamento BOOLEAN NOT NULL,
    PRIMARY KEY (kind, mes, versao, sha256)
);

CREATE TABLE IF NOT EXISTS referencias_rede (
    mes VARCHAR NOT NULL,
    versao INTEGER NOT NULL,
    sha256 VARCHAR NOT NULL,
    base VARCHAR NOT NULL,
    pares BIGINT NOT NULL,
    rede BIGINT NOT NULL,
    diferenca BIGINT NOT NULL,
    PRIMARY KEY (mes, versao, sha256, base)
);

CREATE OR REPLACE VIEW fontes_ativas AS
SELECT * EXCLUDE (recebido_em), 'integral' AS cobertura,
       NULL::VARCHAR AS cliente_id, NULL::VARCHAR AS servidor_id
FROM revisoes_integrais
QUALIFY versao = max(versao) OVER (PARTITION BY kind, mes);
