-- Schéma initial. Exécuté une seule fois, au premier démarrage du volume.
-- TOUTES LES DONNÉES SONT FICTIVES.

CREATE TABLE ambulances (
    id        SERIAL PRIMARY KEY,
    code      TEXT NOT NULL UNIQUE,
    region    TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'available'
              CHECK (status IN ('available', 'en_route', 'on_site', 'offline')),
    last_seen TIMESTAMPTZ
);

-- Table des positions : volumétrie dominante (500 véhicules / 5 s ≈ 8,6 M lignes/jour).
-- Partitionnée par jour pour pouvoir purger / archiver une journée sans VACUUM massif.
-- En production, les partitions sont créées à l'avance par pg_partman (ou un job planifié).
CREATE TABLE positions (
    ambulance_id INT NOT NULL REFERENCES ambulances (id),
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    speed_kmh    REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (ambulance_id, recorded_at)
) PARTITION BY RANGE (recorded_at);

-- Partition par défaut : filet de sécurité pour ne jamais perdre une écriture.
CREATE TABLE positions_default PARTITION OF positions DEFAULT;

-- 500 ambulances fictives réparties sur 5 régions
INSERT INTO ambulances (code, region)
SELECT 'AMB-' || lpad(g::text, 3, '0'),
       (ARRAY['Tunis', 'Sfax', 'Sousse', 'Nabeul', 'Bizerte'])[1 + g % 5]
FROM generate_series(1, 500) AS g;
