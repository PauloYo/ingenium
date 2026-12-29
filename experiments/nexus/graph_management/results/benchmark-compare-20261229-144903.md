# A14 repetido — A × B (20261229-144903)

Mesmo ambiente, mesmo protocolo, 3 rodadas intercaladas por lado. A = commit `43f5af8b`; B = árvore atual. Valores em µs por operação (mediana das rodadas); razão = B/A; dispersão = (máx−mín)/mediana entre rodadas do mesmo lado. Descritivo: sem limiar e sem alegação de ganho.

| N | carga | A µs/op | B µs/op | B/A | dispersão A | dispersão B |
|---|---|---|---|---|---|---|
| 11 | construct_graph | 2.41 | 2.37 | 0.982 | 3% | 0% |
| 11 | construct_flat_catalog_reference | 0.38 | 0.35 | 0.921 | 3% | 7% |
| 11 | get_node | 0.37 | 0.33 | 0.887 | 28% | 5% |
| 11 | get_flat_catalog_reference | 0.22 | 0.19 | 0.875 | 38% | 13% |
| 11 | outgoing_one_hop | 1.55 | 1.43 | 0.923 | 22% | 3% |
| 11 | incoming_one_hop | 1.56 | 1.44 | 0.925 | 22% | 4% |
| 11 | set_activation | 1.40 | 1.29 | 0.920 | 22% | 5% |
| 11 | get_activation | 0.94 | 0.86 | 0.911 | 24% | 4% |
| 11 | clear_activity | 0.69 | 0.63 | 0.912 | 38% | 5% |
| 11 | memória do grafo (bytes) | 17456 | 17456 | 1.000 | — | — |
| 50 | construct_graph | 2.08 | 2.02 | 0.972 | 11% | 7% |
| 50 | construct_flat_catalog_reference | 0.18 | 0.17 | 0.910 | 5% | 6% |
| 50 | get_node | 0.15 | 0.13 | 0.897 | 6% | 5% |
| 50 | get_flat_catalog_reference | 0.07 | 0.07 | 0.908 | 8% | 12% |
| 50 | outgoing_one_hop | 0.83 | 0.81 | 0.978 | 2% | 3% |
| 50 | incoming_one_hop | 0.89 | 0.86 | 0.967 | 2% | 1% |
| 50 | set_activation | 0.71 | 0.67 | 0.937 | 5% | 2% |
| 50 | get_activation | 0.45 | 0.43 | 0.949 | 3% | 4% |
| 50 | clear_activity | 0.21 | 0.19 | 0.908 | 7% | 7% |
| 50 | memória do grafo (bytes) | 74480 | 74480 | 1.000 | — | — |
| 100 | construct_graph | 1.94 | 1.92 | 0.986 | 1% | 55% |
| 100 | construct_flat_catalog_reference | 0.14 | 0.14 | 0.990 | 6% | 4% |
| 100 | get_node | 0.12 | 0.11 | 0.962 | 4% | 5% |
| 100 | get_flat_catalog_reference | 0.06 | 0.06 | 0.970 | 8% | 4% |
| 100 | outgoing_one_hop | 0.75 | 0.75 | 0.993 | 1% | 2% |
| 100 | incoming_one_hop | 0.82 | 0.82 | 0.995 | 2% | 2% |
| 100 | set_activation | 0.62 | 0.61 | 0.986 | 2% | 2% |
| 100 | get_activation | 0.39 | 0.39 | 0.985 | 2% | 2% |
| 100 | clear_activity | 0.14 | 0.14 | 0.983 | 7% | 5% |
| 100 | memória do grafo (bytes) | 148352 | 148352 | 1.000 | — | — |
| 500 | construct_graph | 1.88 | 1.89 | 1.008 | 2% | 1% |
| 500 | construct_flat_catalog_reference | 0.11 | 0.10 | 0.963 | 4% | 2% |
| 500 | get_node | 0.09 | 0.09 | 0.978 | 1% | 2% |
| 500 | get_flat_catalog_reference | 0.04 | 0.04 | 0.955 | 22% | 9% |
| 500 | outgoing_one_hop | 0.74 | 0.73 | 0.975 | 7% | 10% |
| 500 | incoming_one_hop | 0.84 | 0.80 | 0.944 | 1% | 9% |
| 500 | set_activation | 0.51 | 0.52 | 1.019 | 4% | 2% |
| 500 | get_activation | 0.33 | 0.34 | 1.033 | 5% | 1% |
| 500 | clear_activity | 0.08 | 0.08 | 1.035 | 2% | 3% |
| 500 | memória do grafo (bytes) | 724192 | 724192 | 1.000 | — | — |
