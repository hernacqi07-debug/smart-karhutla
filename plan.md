# Rencana Pembersihan & Perbaikan

## 1. File yang Dihapus / Dibatalkan dari repo

| Item | Ukuran | Status | Tindakan |
|------|--------|--------|----------|
| `apakah/` | 7.77 MB | Sudah untracked | **Hapus permanen** (virtualenv yang tidak pernah dipakai) |
| `karhutla.db` | 44 KB | sudah di .gitignore | **Hapus** (file binary di repo tidak dibutuhkan) |
| `SOAL Proyek Akhir Struktur Data.pdf` | 3.88 MB | ter-tracked | **Pertimbangkan hapus** — soalnya tidak relevan dengan kode, upload ke Google Drive/Jupyter docs, atau ganti file PDF ringan |

## 2. README.md — Perbaikan isi usang

- [x] Update bagian "Database" — sekarang ada dukungan PostgreSQL/Supabase
- [x] Update gambar test — 14 test (2 file), bukan 6 (1 file)
- [x] Tambah langkah menggunakan `.env.example` / `DATABASE_URL`
- [x] Root bukan lagi "Pulau Kalimantan", tapi "Indonesia"

## 3. Tambahkan `.env.example` — SELAMAI

```env
# Database URL (opsional)
# Supabase PostgreSQL connection string
# DATABASE_URL=postgresql://user:password@host:port/dbname

# Secret key untuk Flask session
# KARHUTLA_SECRET_KEY=generate_random_secret_here
```

## 4. Commit pembersihan

```
git rm -r apakah/
git rm karhutla.db
git rm "SOAL Proyek Akhir Struktur Data.pdf"
git add README.md .env.example plan.md
git commit -m "docs: bersihkan repo, perbarui README, tambah .env.example"
git push
```

## 5. Estimasi ukuran akhir

- Repo sebelum: ~10.3 MB (7.77 MB apakah/ + 3.88 MB soal + ...)
- Repo sesudah: ~2.6 MB (hanya kode utama + vendor JS)

---

## Status saat ini

- [x] README diperbarui
- [x] .env.example dibuat (tanpa kredensial)
- [ ] file/untracked dihapus (memerlukan akses penuh .git)
- [ ] commit pembersihan

Silakan beri persetujuan untuk menghapus:
1. `apakah/` (7.8 MB)
2. `karhutla.db` (44 KB)
3. `SOAL Proyek Akhir Struktur Data.pdf` (3.9 MB)

Atau beri instruksi lain Anda.

## Alternatif lain yang bisa ditawarkan ke dosen

Jika dosen mensyaratkan file PDF soal tetap ada di repo, Anda bisa:
- Rentangkan PDF itu ke Google Drive, beri link di README
- Konversi jadi file README yang lebih ringan (hanya teks + tautan)
- Gantikan PDF dengan versi *compressed* (misal 1MB)

Pilihan Anda.