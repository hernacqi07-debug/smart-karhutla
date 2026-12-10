# Smart Karhutla Indonesia

Aplikasi web pemetaan, antrean respons cepat, pengelolaan patroli, dan pencarian jalur evakuasi **Kebakaran Hutan dan Lahan (KARHUTLA)** di seluruh Indonesia (38 provinsi). Dibangun sebagai Proyek Akhir Mata Kuliah **Struktur Data** (S1 Pendidikan Teknologi Informasi, Universitas Negeri Surabaya).

---

## 1. Latar Belakang Masalah & Pihak Terdampak

- **Masalah Nyata**: Kebakaran hutan dan lahan gambut (KARHUTLA) di Kalimantan berulang setiap musim kemarau, menimbulkan kerusakan ekosistem, emisi karbon tinggi, serta kabut asap pekat yang melumpuhkan aktivitas warga dan menutup akses jalan darat.
- **Pihak Terdampak**:
  - **Warga Lokal**: terdampak kabut asap (ISPU berbahaya) dan membutuhkan informasi jalur evakuasi yang aman dari penutupan jalan.
  - **Relawan Lapangan & Manggala Agni**: membutuhkan jadwal patroli rutin di titik rawan gambut serta pemetaan sumber air (*embung*) terdekat menuju titik api.
  - **Admin / Petugas BPBD**: membutuhkan sistem antrean laporan masuk yang teratur, rekap luas wilayah terbakar secara cepat, dan riwayat aksi yang aman (*undo*).

## 2. Tujuan & Kontribusi Nyata terhadap SDGs

| Tujuan SDGs | Alasan Pemilihan & Kontribusi Nyata Aplikasi |
| --- | --- |
| **SDG 13 — Penanganan Perubahan Iklim** | Mempercepat verifikasi laporan warga (`Queue`) dan penentuan rute pemadaman terdekat (`Graph Dijkstra`) untuk menekan durasi kebakaran dan emisi karbon lahan gambut. |
| **SDG 15 — Ekosistem Daratan** | Memetakan hierarki wilayah terdampak secara terstruktur (`Tree` & `Rekursif`) serta mengoordinasikan jadwal patroli berulang (`Linked List`) untuk melindungi kawasan hutan gambut Kalimantan. |
| **SDG 11 — Kota & Permukiman Berkelanjutan** | Menyediakan fitur pencarian jalur evakuasi 4-tahap (`Posko → Sumber Air → Titik Api → Evakuasi`) yang otomatis menghindari ruas jalan tertutup asap. |

---

## 3. Arsitektur & Penerapan 6 Struktur Data Wajib + Multi-User DB

Seluruh struktur data diimplementasikan secara manual di folder [`structures/`](structures/). Basis datanya adalah **SQLite lokal** (`karhutla.db`), tetapi proyek mendukung **PostgreSQL/Supabase** secara opsional lewat variabel lingkungan `DATABASE_URL` — cukup set di `.env` dan aplikasi otomatis beralih ke database cloud. Lihat [`.env.example`](.env.example) untuk contoh konfigurasi.

| No | Konsep Wajib | Implementasi & File | Fungsi di Aplikasi | Operasi Utama & Kompleksitas |
| --- | --- | --- | --- | --- |
| 1 | **Stack (LIFO)** | `ActivityStack` ([`stack.py`](structures/stack.py)) | Riwayat aktivitas petugas & fitur **Undo** aksi terakhir (misal membatalkan verifikasi laporan atau penutupan jalan). | `push` $O(1)$, `pop` $O(1)$, `peek` $O(1)$, `search` $O(n)$, `display` $O(n)$ |
| 2 | **Queue (FIFO)** | `ReportQueue` ([`queue.py`](structures/queue.py)) | Antrean laporan titik api dari warga agar diproses secara adil berdasarkan urutan waktu masuk. | `enqueue` $O(1)$, `dequeue` $O(1)$, `peek` $O(1)$, `search` $O(n)$, `display` $O(n)$ |
| 3 | **Linked List** | `PatrolLinkedList` ([`linked_list.py`](structures/linked_list.py)) | Daftar dinamis unit patroli gambut dengan pointer berputar (*repeat*) untuk rotasi jadwal patroli. | `insert_first` $O(1)$, `insert_last` $O(n)$, `delete` $O(n)$, `search` $O(n)$, `next_repeat` $O(1)$ |
| 4 | **Tree** | `RegionTree` ([`tree.py`](structures/tree.py)) | Hierarki wilayah terdampak (`Indonesia → Pulau → Provinsi → Kab/Kota → Kecamatan → Titik Api`). | `insert` $O(n)$, `delete` $O(n)$, `traverse_preorder_recursive` $O(n)$, `traverse_level_order` $O(n)$ |
| 5 | **Rekursif** | `RegionTree` & `KarhutlaGraph` | Menelusuri cabang *Tree* untuk menjumlahkan total luas terbakar (ha) dan titik api per provinsi, pencarian wilayah, serta `dfs_recursive` pada *Graph*. | Waktu $O(n)$ / $O(V+E)$, Ruang $O(h)$ call stack |
| 6 | **Graph** | `KarhutlaGraph` ([`graph.py`](structures/graph.py)) | Pemetaan posko, sumber air (*water*), titik api (*hotspot*), dan lokasi evakuasi beserta bobot jarak (km) & status jalan (*open/blocked*). | `dijkstra_shortest_path` $O((V+E)\log V)$, `dijkstra_multi_waypoint`, `bfs` $O(V+E)$, `dfs_recursive` $O(V+E)$ |
| 7 | **Database Multi-User** | SQLite ([`db.py`](database/db.py)) | Persistensi data laporan, wilayah, jadwal patroli, graf rute, log aktivitas, dan autentikasi 3 peran (`admin`, `relawan`, `warga`) dengan *password hashing*. | Relasional SQLite + *Role-Based Access Control* |

### Alasan Pemilihan & Perbandingan Struktur Data
- **Stack vs Queue**: `Queue` (FIFO) dipilih untuk antrean laporan warga agar laporan pertama yang masuk segera ditangani lebih dulu, sedangkan `Stack` (LIFO) dipilih untuk fitur *Undo* karena pembatalan selalu menargetkan aksi paling akhir.
- **Linked List vs Array Statis**: `PatrolLinkedList` memudahkan penyisipan unit prioritas di awal (`insert_first` $O(1)$), penghapusan dinamis, dan perpindahan giliran berulang (`next_repeat` $O(1)$) tanpa perlu menggeser indeks elemen.
- **Tree + Rekursif vs Tabel Datar**: `RegionTree` merepresentasikan struktur bertingkat wilayah Indonesia secara alami; fungsi rekursif membuat agregasi luas terbakar dari kecamatan hingga tingkat pulau menjadi ringkas dan modular.
- **Graph (Adjacency List) vs Matrix**: *Adjacency List* lebih hemat memori ($O(V + E)$) dibanding *Adjacency Matrix* ($O(V^2)$) untuk jaringan jalan nasional yang *sparse*.

---

## 4. Cara Menjalankan Aplikasi

### Prasyarat
- Python 3.10+

### Langkah Instalasi & Menjalankan
```powershell
# 1. Clone repository
git clone https://github.com/hernacqi07-debug/smart-karhutla.git
cd smart-karhutla

# 2. (Opsional) Buat .env dari contoh berikut
copy .env.example .env
# edit .env untuk set DATABASE_URL=jika ingin pakai Supabase/PostgreSQL

# 3. Buat virtual environment & install dependensi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 4. Jalankan server Flask
python app.py
```
Buka browser dan kunjungi **`http://127.0.0.1:5000`**.

### Pengaturan Database & Supabase Auth
- **SQLite** (default lokal): langsung pakai `karhutla.db` di folder root.
- **Supabase/PostgreSQL + Supabase Auth**: set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, dan `KARHUTLA_SECRET_KEY` di `.env` (atau Environment Variables Vercel). Lihat contoh di [`.env.example`](.env.example).

### Autentikasi Multi-User
- Daftar akun baru melalui tab **Daftar** pada halaman `/login` menggunakan **Email**, **Kata sandi**, dan pilihan peran (**Warga / Pelapor**, **Relawan Lapangan**, atau **Admin / Petugas BPBD**).
- Akun dengan peran **Admin** memiliki sakelar **Mode Presentasi** di sidebar untuk menampilkan label Struktur Data, SDGs, dan **Lab Struktur Data**.

---

## 5. Bukti Pengujian

### Pengujian Otomatis (`pytest`)
Pengujian otomatis (`pytest`) mencakup **15 test** (6 struktur data + integrasi multi-user, revisi fitur, & nationwide):
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Hasil pengujian (terbaru):
```text
tests/test_nationwide.py::test_ada_38_provinsi PASSED                    [  6%]
tests/test_nationwide.py::test_provinsi_terdekat PASSED                  [ 13%]
tests/test_nationwide.py::test_batas_indonesia PASSED                    [ 20%]
tests/test_nationwide.py::test_laporan_dengan_pin_menyimpan_koordinat_dan_provinsi PASSED [ 26%]
tests/test_nationwide.py::test_pin_di_luar_indonesia_ditolak PASSED      [ 33%]
tests/test_nationwide.py::test_meta_berisi_provinsi PASSED               [ 40%]
tests/test_nationwide.py::test_migrasi_idempoten_dan_akar_indonesia PASSED [ 46%]
tests/test_nationwide.py::test_rute_nasional_terhubung PASSED            [ 53%]
tests/test_structures.py::test_stack_lifo_operations PASSED              [ 60%]
tests/test_structures.py::test_queue_fifo_operations PASSED              [ 66%]
tests/test_structures.py::test_linked_list_dynamic_and_repeat PASSED     [ 73%]
tests/test_structures.py::test_tree_and_recursive_aggregation PASSED     [ 80%]
tests/test_structures.py::test_graph_dijkstra_bfs_dfs PASSED             [ 86%]
tests/test_structures.py::test_flask_multiuser_and_queue_undo_flow PASSED [ 93%]
tests/test_structures.py::test_revisions_verify_by_id_patrol_and_autodetect_route PASSED [100%]

============================= 15 passed in ~5s ==============================
```

### Pengujian Interaktif di Browser
1. Daftar dan login menggunakan akun peran **Admin / Petugas BPBD**.
2. Aktifkan sakelar **Mode Presentasi** di sidebar kiri bawah.
3. Buka menu **Lab Struktur Data** untuk menguji langsung operasi `Push/Pop/Peek`, `Enqueue/Dequeue`, `Insert First/Last/Next Repeat/Delete`, `Tree Search/Preorder/Level-Order`, serta `Dijkstra/BFS/DFS Rekursif`.

---

## 6. Etika Data & Sumber Pustaka
- Seluruh data titik api, luas wilayah, dan akun pengguna awal adalah **data simulasi** berbasis wilayah nyata di Indonesia (tanpa menggunakan data pribadi pengguna asli).
- Pustaka & sumber pihak ketiga: [Flask](https://flask.palletsprojects.com/), [Leaflet.js](https://leafletjs.com/) & [Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster) (disertakan lokal di `static/vendor`), peta dasar [Esri Gray Canvas](https://www.arcgis.com/) (cadangan: [OpenStreetMap](https://www.openstreetmap.org/)), pencarian nama lokasi [Nominatim](https://nominatim.org/), serta font [Geist](https://vercel.com/font) (disertakan lokal di `static/fonts`).

## 7. Pembaruan UI/UX & Cakupan Nasional
- **Desain**: bahasa desain Apple (material kaca, tipografi rapat, animasi spring, sheet bawah di ponsel). Palet kertas hangat + hijau pinus untuk antarmuka; oranye bara hanya untuk data api dan aksi lapor. Mode **Otomatis / Terang / Gelap** (disimpan di `localStorage`).
- **Lapor titik api dengan pin di peta**: ketuk peta (atau tahan lama) untuk menjatuhkan pin yang bisa digeser, nama lokasi dan provinsi terisi otomatis, pilih keparahan dan catatan cepat, lalu kirim. Koordinat disimpan di kolom `reports.lat/lng`.
- **Cakupan nasional**: 38 provinsi (`database/geo.py`), pohon wilayah berakar `Indonesia`, graf jalur ditambah Sumatera, Sulawesi, Nusa Tenggara, dan Papua. Database lama otomatis dimigrasi saat aplikasi dijalankan (`migrate_nationwide`, idempoten).
- **Peta**: penanda ala Apple Maps, cluster, filter lapisan, pencarian provinsi/posko/laporan, pintasan pulau, rute dengan animasi garis, dan tampilan skematik.
- **Keamanan**: seluruh teks dari pengguna di-escape sebelum ditampilkan (sebelumnya disisipkan mentah ke HTML).
