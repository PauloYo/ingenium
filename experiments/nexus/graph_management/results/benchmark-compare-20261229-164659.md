# A14 repetido — A × B (20261229-164659)

Mesmo ambiente, mesmo protocolo, 3 rodadas intercaladas por lado. A = commit `43f5af8b`; B = árvore atual. Valores em µs por operação (mediana das rodadas); razão = B/A; dispersão = (máx−mín)/mediana entre rodadas do mesmo lado. Descritivo: sem limiar e sem alegação de ganho.

| N | carga | A µs/op | B µs/op | B/A | dispersão A | dispersão B |
|---|---|---|---|---|---|---|
| 11 | construct_graph | 2.28 | 2.28 | 1.000 | 2% | 3% |
| 11 | construct_flat_catalog_reference | 0.34 | 0.33 | 0.969 | 9% | 7% |
| 11 | get_node | 0.33 | 0.33 | 0.998 | 2% | 3% |
| 11 | get_flat_catalog_reference | 0.21 | 0.20 | 0.994 | 8% | 3% |
| 11 | outgoing_one_hop | 1.41 | 1.43 | 1.010 | 1% | 7% |
| 11 | incoming_one_hop | 1.42 | 1.42 | 0.995 | 3% | 1% |
| 11 | set_activation | 1.28 | 1.30 | 1.015 | 3% | 3% |
| 11 | get_activation | 0.84 | 0.84 | 0.997 | 2% | 6% |
| 11 | clear_activity | 0.65 | 0.65 | 1.000 | 2% | 3% |
| 11 | memória do grafo (bytes) | 17456 | 17456 | 1.000 | — | — |
| 50 | construct_graph | 1.95 | 1.76 | 0.905 | 6% | 12% |
| 50 | construct_flat_catalog_reference | 0.17 | 0.17 | 1.004 | 2% | 11% |
| 50 | get_node | 0.14 | 0.14 | 1.032 | 3% | 8% |
| 50 | get_flat_catalog_reference | 0.07 | 0.07 | 0.965 | 7% | 10% |
| 50 | outgoing_one_hop | 0.78 | 0.81 | 1.032 | 4% | 3% |
| 50 | incoming_one_hop | 0.86 | 0.86 | 1.001 | 4% | 6% |
| 50 | set_activation | 0.65 | 0.66 | 1.008 | 6% | 4% |
| 50 | get_activation | 0.42 | 0.42 | 0.991 | 6% | 3% |
| 50 | clear_activity | 0.20 | 0.20 | 0.982 | 8% | 5% |
| 50 | memória do grafo (bytes) | 74480 | 74480 | 1.000 | — | — |
| 100 | construct_graph | 1.83 | 1.90 | 1.042 | 5% | 4% |
| 100 | construct_flat_catalog_reference | 0.13 | 0.13 | 0.977 | 4% | 12% |
| 100 | get_node | 0.12 | 0.12 | 0.972 | 10% | 9% |
| 100 | get_flat_catalog_reference | 0.06 | 0.06 | 0.941 | 7% | 5% |
| 100 | outgoing_one_hop | 0.74 | 0.74 | 1.001 | 5% | 2% |
| 100 | incoming_one_hop | 0.81 | 0.81 | 0.992 | 4% | 1% |
| 100 | set_activation | 0.61 | 0.60 | 0.997 | 3% | 3% |
| 100 | get_activation | 0.38 | 0.38 | 0.982 | 2% | 2% |
| 100 | clear_activity | 0.14 | 0.14 | 1.017 | 5% | 8% |
| 100 | memória do grafo (bytes) | 148352 | 148352 | 1.000 | — | — |
| 500 | construct_graph | 1.84 | 1.83 | 0.995 | 1% | 5% |
| 500 | construct_flat_catalog_reference | 0.10 | 0.10 | 0.996 | 1% | 7% |
| 500 | get_node | 0.09 | 0.08 | 0.974 | 10% | 6% |
| 500 | get_flat_catalog_reference | 0.04 | 0.04 | 1.027 | 14% | 8% |
| 500 | outgoing_one_hop | 0.70 | 0.67 | 0.956 | 10% | 12% |
| 500 | incoming_one_hop | 0.79 | 0.79 | 1.008 | 8% | 2% |
| 500 | set_activation | 0.50 | 0.48 | 0.956 | 2% | 5% |
| 500 | get_activation | 0.32 | 0.33 | 1.018 | 0% | 7% |
| 500 | clear_activity | 0.08 | 0.08 | 1.000 | 7% | 6% |
| 500 | memória do grafo (bytes) | 724192 | 724192 | 1.000 | — | — |
