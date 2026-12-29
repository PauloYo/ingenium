# A14 repetido — A × B (20261229-144537)

Mesmo ambiente, mesmo protocolo, 3 rodadas intercaladas por lado. A = commit `43f5af8b`; B = árvore atual. Valores em µs por operação (mediana das rodadas); razão = B/A; dispersão = (máx−mín)/mediana entre rodadas do mesmo lado. Descritivo: sem limiar e sem alegação de ganho.

| N | carga | A µs/op | B µs/op | B/A | dispersão A | dispersão B |
|---|---|---|---|---|---|---|
| 11 | construct_graph | 2.39 | 3.72 | 1.558 | 47% | 86% |
| 11 | construct_flat_catalog_reference | 0.37 | 0.50 | 1.350 | 34% | 65% |
| 11 | get_node | 0.36 | 0.47 | 1.326 | 30% | 49% |
| 11 | get_flat_catalog_reference | 0.23 | 0.27 | 1.215 | 24% | 59% |
| 11 | outgoing_one_hop | 1.52 | 2.00 | 1.314 | 34% | 72% |
| 11 | incoming_one_hop | 1.47 | 1.98 | 1.343 | 42% | 75% |
| 11 | set_activation | 1.33 | 1.75 | 1.310 | 40% | 78% |
| 11 | get_activation | 0.88 | 1.19 | 1.353 | 47% | 70% |
| 11 | clear_activity | 0.66 | 0.84 | 1.265 | 11% | 67% |
| 11 | memória do grafo (bytes) | 17456 | 17456 | 1.000 | — | — |
| 50 | construct_graph | 2.09 | 3.22 | 1.542 | 7% | 64% |
| 50 | construct_flat_catalog_reference | 0.17 | 0.25 | 1.465 | 56% | 73% |
| 50 | get_node | 0.21 | 0.21 | 1.007 | 68% | 64% |
| 50 | get_flat_catalog_reference | 0.07 | 0.10 | 1.472 | 112% | 75% |
| 50 | outgoing_one_hop | 0.83 | 1.33 | 1.607 | 68% | 67% |
| 50 | incoming_one_hop | 0.98 | 1.31 | 1.329 | 36% | 70% |
| 50 | set_activation | 0.85 | 1.01 | 1.194 | 20% | 75% |
| 50 | get_activation | 0.46 | 0.65 | 1.409 | 30% | 68% |
| 50 | clear_activity | 0.33 | 0.26 | 0.793 | 56% | 61% |
| 50 | memória do grafo (bytes) | 74480 | 74480 | 1.000 | — | — |
| 100 | construct_graph | 2.51 | 3.07 | 1.223 | 94% | 80% |
| 100 | construct_flat_catalog_reference | 0.22 | 0.20 | 0.903 | 67% | 89% |
| 100 | get_node | 0.25 | 0.18 | 0.730 | 33% | 68% |
| 100 | get_flat_catalog_reference | 0.12 | 0.06 | 0.478 | 30% | 48% |
| 100 | outgoing_one_hop | 1.72 | 0.99 | 0.576 | 44% | 47% |
| 100 | incoming_one_hop | 1.75 | 0.83 | 0.475 | 54% | 61% |
| 100 | set_activation | 1.36 | 0.62 | 0.457 | 34% | 59% |
| 100 | get_activation | 0.85 | 0.41 | 0.477 | 47% | 58% |
| 100 | clear_activity | 0.27 | 0.14 | 0.538 | 12% | 35% |
| 100 | memória do grafo (bytes) | 148352 | 148352 | 1.000 | — | — |
| 500 | construct_graph | 4.75 | 1.94 | 0.409 | 32% | 66% |
| 500 | construct_flat_catalog_reference | 0.22 | 0.10 | 0.457 | 11% | 69% |
| 500 | get_node | 0.20 | 0.09 | 0.426 | 12% | 70% |
| 500 | get_flat_catalog_reference | 0.09 | 0.04 | 0.393 | 10% | 73% |
| 500 | outgoing_one_hop | 1.85 | 0.72 | 0.392 | 30% | 61% |
| 500 | incoming_one_hop | 1.84 | 0.84 | 0.456 | 22% | 48% |
| 500 | set_activation | 1.39 | 0.53 | 0.385 | 27% | 80% |
| 500 | get_activation | 0.79 | 0.35 | 0.444 | 11% | 73% |
| 500 | clear_activity | 0.17 | 0.09 | 0.495 | 16% | 59% |
| 500 | memória do grafo (bytes) | 724192 | 724192 | 1.000 | — | — |
