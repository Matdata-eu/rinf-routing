// The real-data scenarios' trains (tests/acceptance/trains.yaml, section rinf) as the browser keeps
// them in localStorage rr.trains: tests/acceptance/adapter.train() output. Regenerate after a
// change there:
//   cd tests/acceptance && python -c "import yaml, json, adapter; t = yaml.safe_load(open('trains.yaml'))['rinf']; print(json.dumps([adapter.train(k, t, 'rinf') for k in ['emu-norway-15kv', 'diesel-norway', 'freight-multisystem-600']], indent=2))"
import type { Train } from '../../src/api/types';

export const TRAINS: Train[] = [
  {
    "id": "emu-norway-15kv",
    "label": "emu-norway-15kv",
    "vehicles": [
      {
        "id": "v0",
        "label": "EMU 15 kV 16.7 Hz",
        "values": {
          "wheelSetGauge": [
            "http://data.europa.eu/949/concepts/nominal-track-gauges/30"
          ],
          "energySupplySystem": [
            "http://data.europa.eu/949/concepts/energy-supply-systems/AC20"
          ],
          "gaugingProfile": [
            "http://data.europa.eu/949/concepts/gaugings/30"
          ],
          "trainLength": 108.0
        }
      }
    ],
    "groups": [
      {
        "vehicle": "v0",
        "count": 1,
        "kind": "traction",
        "roles": [
          "leading_cab",
          "pantograph_raised"
        ]
      }
    ],
    "values": {}
  },
  {
    "id": "diesel-norway",
    "label": "diesel-norway",
    "vehicles": [
      {
        "id": "v0",
        "label": "Diesel multiple unit",
        "values": {
          "wheelSetGauge": [
            "http://data.europa.eu/949/concepts/nominal-track-gauges/30"
          ],
          "energySupplySystem": [
            "http://data.europa.eu/949/concepts/contact-line-systems/40"
          ],
          "gaugingProfile": [
            "http://data.europa.eu/949/concepts/gaugings/30"
          ],
          "trainLength": 60.0
        }
      }
    ],
    "groups": [
      {
        "vehicle": "v0",
        "count": 1,
        "kind": "traction",
        "roles": [
          "leading_cab"
        ]
      }
    ],
    "values": {}
  },
  {
    "id": "freight-multisystem-600",
    "label": "freight-multisystem-600",
    "vehicles": [
      {
        "id": "v0",
        "label": "Multi-system locomotive",
        "values": {
          "wheelSetGauge": [
            "http://data.europa.eu/949/concepts/nominal-track-gauges/30"
          ],
          "energySupplySystem": [
            "http://data.europa.eu/949/concepts/energy-supply-systems/AC20",
            "http://data.europa.eu/949/concepts/energy-supply-systems/AC10",
            "http://data.europa.eu/949/concepts/energy-supply-systems/DC30"
          ],
          "gaugingProfile": [
            "http://data.europa.eu/949/concepts/gaugings/30"
          ],
          "trainLength": 19.0
        }
      },
      {
        "id": "v1",
        "label": "Intermodal wagon",
        "values": {
          "wheelSetGauge": [
            "http://data.europa.eu/949/concepts/nominal-track-gauges/30"
          ],
          "gaugingProfile": [
            "http://data.europa.eu/949/concepts/gaugings/30"
          ],
          "trainLength": 20.0
        }
      }
    ],
    "groups": [
      {
        "vehicle": "v0",
        "count": 1,
        "kind": "traction",
        "roles": [
          "leading_cab",
          "pantograph_raised"
        ]
      },
      {
        "vehicle": "v1",
        "count": 29,
        "kind": "load",
        "roles": []
      }
    ],
    "values": {}
  }
];
