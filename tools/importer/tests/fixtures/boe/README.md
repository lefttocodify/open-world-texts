# Raw copies from Spain's official gazette

Fuente de los datos: [Agencia Estatal Boletín Oficial del Estado](https://www.boe.es).

These five files are raw copies of consolidated texts from the open data interface of the Agencia Estatal Boletín Oficial del Estado, kept as test fixtures for the gazette's adapter, [`boe.py`](../../../boe.py). Each is the interface's answer for `https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/<norm>`, in XML, byte for byte, compressed with gzip. The SHA-256 below is that of the uncompressed bytes, so it is the copy's `raw_sha256`.

Each is a consolidated text for information only (*texto consolidado de carácter meramente informativo*). Only the texts published in the electronic edition of the Boletín Oficial del Estado are official and authentic. The agency does not take part in, sponsor or support this project. Its conditions of reuse, and the credit they ask for, are in [`NOTICE`](../../../../../NOTICE).

| File | Norm | Why it is here | Last updated by the agency | Fetched | SHA-256 of the copy |
| --- | --- | --- | --- | --- | --- |
| `BOE-A-1978-31229.xml.gz` | Constitución Española. | A text of constitutional rank, with four amendments | 2026-11-04 | 2026-12-10T08:44:16Z | `cfb83636174b516a794b79b3d6077792a7d0f3b188ed1fe704263415b2387f2e` |
| `BOE-A-2015-11430.xml.gz` | Real Decreto Legislativo 2/2015, de 23 de octubre, por el que se aprueba el texto refundido de la Ley del Estatuto de los Trabajadores. | A long code with many versions | 2026-12-10 | 2026-12-10T08:44:20Z | `c6cb0a0ba03efe6b9801c2bf604b16a3c2648c815b19a303948c0c7ee23baf51` |
| `BOE-A-2018-16672.xml.gz` | Ley Orgánica 2/2018, de 5 de diciembre, para la modificación de la Ley Orgánica 5/1985, de 19 de junio, del Régimen Electoral General para garantizar el derecho de sufragio de todas las personas con discapacidad. | A short law | 2025-12-20 | 2026-12-10T08:44:20Z | `a0273bfbd469bd37b73dcc2ede3e6984c02214f75f3e9a03f979b8ed77145cf3` |
| `BOE-A-2007-5585.xml.gz` | Ley 3/2007, de 15 de marzo, reguladora de la rectificación registral de la mención relativa al sexo de las personas. | A repealed norm | 2025-12-19 | 2026-12-10T08:44:21Z | `8c243e9217857d4deddc2be36208a10b7bb15b6ce4e5daf66a5d84aea193d2f6` |
| `DOGC-f-2019-90507.xml.gz` | Ley 3/2019, de 17 de junio, de los espacios agrarios | A regional law, of Catalonia, published by the agency in Spanish | 2026-03-05 | 2026-12-10T08:44:22Z | `b9b230ff485601e174e368c0f4911776c762983ecc56c1a7088113df35eb5f8a` |
