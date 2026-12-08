# Schéma de la base FutureKawa (normalisé, anglais)

Migration : `sql/2026-12-08_migrate_to_normalized.sql` (depuis le schéma plat
`countries / batches / measures / alerts`). Ids entiers générés par la base,
clés étrangères `DEFERRABLE INITIALLY IMMEDIATE`.

```mermaid
erDiagram
    country ||--o{ warehouse : "a"
    country ||--o{ farm : "a"
    warehouse ||--o{ sensor : "équipe"
    warehouse ||--o{ batch : "stocke"
    farm ||--o{ batch : "produit"
    sensor ||--o{ measurement : "relève"
    batch ||--o{ measurement : "concerne"
    measurement ||--o{ alert : "déclenche"

    country {
        int id PK
        varchar60 name
        float ideal_temperature
        float temperature_threshold "tolérance ±"
        float ideal_humidity
        float humidity_threshold "tolérance ±"
        varchar120 manager_email
        bool alerts_activated
        timestamptz last_updated
    }
    warehouse {
        int id PK
        varchar200 address
        int country_id FK
    }
    farm {
        int id PK
        varchar100 name
        varchar255 location
        int country_id FK
    }
    sensor {
        int id PK
        varchar255 description
        varchar255 mqtt_topic "ex. bresil/entrepot1/mesures"
        int warehouse_id FK
    }
    batch {
        int id PK
        varchar20 code UK "ex. LOT-BR-001"
        timestamptz storage_date
        varchar20 status "ok | expired"
        int warehouse_id FK
        int farm_id FK
    }
    measurement {
        int id PK
        double temperature
        double humidity
        timestamptz timestamp
        int sensor_id FK
        int batch_id FK
    }
    alert {
        int id PK
        varchar20 type "temperature | humidity | expiration"
        varchar20 severity "low | critical"
        varchar255 message
        timestamptz start_date
        timestamptz end_date "NULL = ouverte"
        timestamptz email_sent_date
        varchar120 ended_by "'system' si fermée automatiquement"
        int measurement_id FK
    }
```

## Valeurs actuelles

| Table | Lignes | Détail |
|---|---|---|
| country | 3 | Brazil, Ecuador, Colombia |
| warehouse | 3 | 1 par pays (anciens `entrepot-bresil-1`…), `address` vide |
| farm | 3 | Fazenda Santa Ines, Zaruma exploitation, Salento exploitation |
| sensor | 3 | 1 par entrepôt, `mqtt_topic` = topic réel du capteur |
| batch | 3 | `LOT-BR-001` (id 1), `LOT-EQ-001` (id 2), `LOT-CB-001` (id 3) — `code` remis le 08/12 (`sql/2026-12-08_add_batch_code.sql`), saisi à la création du lot, unique |
| measurement | 4 755 | `sensor_id` toujours renseigné, `batch_id` hérité de l'ancien schéma |
| alert | 5 | les alertes ouvertes au moment de la migration |

## Règles portées par le code (pas par la base)

- **Pays d'une alerte** : `alert → measurement → sensor → warehouse → country`.
- **Péremption** : constante `SHELF_LIFE_DAYS = 365` dans l'API, identique pour tous les pays.
  Une alerte de péremption n'a pas de mesure : elle est rattachée au lot par son
  message (`Batch #<id> expired: …`).
- **Une seule alerte ouverte par anomalie** : vérifié par l'API (type + capteur, ou lot
  pour la péremption), pas par une contrainte en base.
- **Statut `in_alert`** : calculé par le front et la synchro Odoo, jamais stocké.
- **Capteur d'une mesure MQTT** : le subscriber cherche `sensor.mqtt_topic = <topic>` ;
  un topic inconnu est ignoré.

## Intégration CRM (Odoo)

Aucun code ne dépend du nom d'un pays : la clé Odoo, le routage du backend et le
front n'utilisent que `country.id`. Renommer un pays ne change que l'affichage.


| Champ Odoo `stock.lot` | Valeur FutureKawa |
|---|---|
| `name` | `batch.code`, ex. `LOT-BR-001` (affichage) |
| `x_futurekawa_lot_id` | `<country.id>:<batch.id>`, ex. `1:1` (clé de correspondance) |
| `x_futurekawa_pays` | `country.name` (affichage seulement) |
| `x_futurekawa_exploitation` | `farm.name` |
| `x_futurekawa_entrepot_id` | `batch.warehouse_id` |
| `x_futurekawa_date_stockage` | `batch.storage_date` |
| `x_futurekawa_statut` | `ok` / `in_alert` / `expired` |

Les noms techniques des champs Odoo restent en français : les renommer dans un Odoo
en service ferait perdre leurs données. Seules les valeurs ont changé.
Une correction faite dans Odoo (exploitation, entrepôt, date) remonte en `farm_id`,
`warehouse_id`, `storage_date` ; une exploitation inconnue n'est pas créée.
