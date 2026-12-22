# Báo cáo kiểm thử, phân tích nguyên nhân và đề xuất giải pháp cho chức năng Tìm kiếm Sản phẩm

## 1. Bối cảnh & Phương pháp kiểm thử

- **Mục tiêu**: Kiểm tra hành vi thực tế của chức năng tìm kiếm sản phẩm trên website (`GET /search/`), lý giải nguyên nhân gây ra 2 hiện tượng:
  1. Tìm `"chuột logitech"` nhưng kết quả trả về **Bàn phím Logitech** đứng trước **Chuột Logitech**.
  2. Tìm `"Chuột Razer Không dây Viper V4 Pro Đen"` có tìm thấy sản phẩm nhưng bị **vùi lấp bởi rất nhiều sản phẩm nhiễu**.
- **Hàm kiểm thử**: Sử dụng trực tiếp các hàm hiện tại của project trong `products/views.py`:
  - `_apply_search_query(queryset, search_query)` (dòng 228–249)
  - `_apply_listing_sorting(queryset, sort_param)` (dòng 209–225)
  - `search_products(request)` (dòng 429–511, mặc định `sort_param = 'name-asc'`, `_LISTING_PAGE_SIZE = 50`)
- **Dữ liệu kiểm thử thực tế (DB `tg1`)**:
  - Tổng số sản phẩm đang hoạt động (`is_active=True`): **134** sản phẩm.
  - Các danh mục hiện có: `Bàn phím`, `Chuột`, `Microphone`, `Tai nghe`, `Tay cầm`.

---

## 2. Kết quả kiểm thử thực tế

### 2.1. Trường hợp 1: Từ khóa `"chuột logitech"`

- **Số lượng kết quả trả về**: **44 / 134** sản phẩm (chiếm **32.8%** toàn bộ catalog).
- **Tokens tách được**: `['chuột', 'logitech']`.
- **Phân bố theo danh mục**:
  - `Bàn phím`: 6 sản phẩm
  - `Chuột`: 33 sản phẩm
  - `Tai nghe`: 5 sản phẩm
- **Thứ tự hiển thị thực tế (mặc định `sort='name-asc'`)**:
  - **Vị trí 1 – 6**: Toàn bộ là **Bàn phím Logitech** (khớp token `'logitech'`):
    1. `[Bàn phím] Bàn phím gaming Logitech G512 X 75 TMR 8K Black`
    2. `[Bàn phím] Bàn phím gaming Logitech G512 X 75 TMR 8K White`
    3. `[Bàn phím] Bàn phím gaming Logitech G512 X 98 TMR 8K Black`
    4. `[Bàn phím] Bàn phím gaming Logitech G512 X 98 TMR 8K White`
    5. `[Bàn phím] Bàn phím Logitech G915 X Lightspeed TKL Clicky Wireless Black`
    6. `[Bàn phím] Bàn phím Logitech G915 X Lightspeed TKL Tactile Wireless Black`
  - **Vị trí 7 – 25**: Các mẫu **Chuột của hãng khác** (ASUS, ATK, Acer, Rapoo, Razer, HyperX...) vì khớp token `'chuột'`.
  - **Vị trí 26 – 32 & 39**: **8 sản phẩm Chuột Logitech** thực sự cần tìm mới xuất hiện:
    - Vị trí 26: `Chuột không dây Logitech M331 Silent Black`
    - Vị trí 27: `Chuột không dây Logitech Signature Comfort M840 L White`
    - Vị trí 28: `Chuột Logitech G Pro 2 Lightspeed Wireless Magenta`
    - Vị trí 29: `Chuột Logitech G Pro X Superlight 2 Black`
    - Vị trí 30: `Chuột Logitech G Pro X Superlight 2 SE White`
    - Vị trí 31: `Chuột Logitech G102 LightSync Black`
    - Vị trí 32: `Chuột Logitech G502 Hero Gaming`
    - Vị trí 39: `Logitech Pro X2 Superstrike Lightspeed` *(lưu ý: tên sản phẩm này **không chứa chữ "Chuột"**, chỉ nằm trong danh mục `Chuột`)*.

---

### 2.2. Trường hợp 2: Từ khóa `"Chuột Razer Không dây Viper V4 Pro Đen"`

- **Số lượng kết quả trả về**: **99 / 134** sản phẩm (chiếm **73.9%** toàn bộ catalog).
- **Tokens tách được (8 tokens)**: `['Chuột', 'Razer', 'Không', 'dây', 'Viper', 'V4', 'Pro', 'Đen']`.
- **Phân bố theo danh mục**:
  - `Bàn phím`: 17 sản phẩm
  - `Chuột`: 33 sản phẩm
  - `Microphone`: 12 sản phẩm
  - `Tai nghe`: 21 sản phẩm
  - `Tay cầm`: 16 sản phẩm
- **Thứ tự hiển thị thực tế**:
  - **Vị trí 1 – 17**: Toàn bộ là **Bàn phím** (AULA, E-Dra, ASUS, AKKO) vì tên có chứa các từ rời như `'Pro'`, `'Đen'`, `'Không'`, `'dây'`.
  - **Vị trí 18 – 47**: Chuột của các hãng khác (ASUS, ATK, Acer, Rapoo, Logitech, HyperX...) và các mẫu chuột Razer khác.
  - **Vị trí 48 / 99**: `Chuột Razer Không dây Viper V4 Pro Trắng`
  - **Vị trí 49 / 99**: **`Chuột Razer Không dây Viper V4 Pro Đen`** — sản phẩm khớp chính xác 100% bị đẩy xuống **gần cuối trang 1**.
- **So sánh nếu lọc theo logic `AND` (khớp đủ các token)**: Chỉ có đúng **1 sản phẩm** duy nhất là `Chuột Razer Không dây Viper V4 Pro Đen`.

---

### 2.3. Kiểm thử bổ sung (mở rộng để đối chứng)

| Từ khóa | Số kết quả | Phân bố danh mục | Nhận xét |
|---|---:|---|---|
| `"bàn phím logitech"` | 44 / 134 | Bàn phím: 31, Chuột: 8, Tai nghe: 5 | Top 15 là Bàn phím ASUS, AULA, E-Dra; Bàn phím Logitech đứng từ vị trí 16. |
| `"tai nghe không dây"` | 65 / 134 | Bàn phím: 10, Chuột: 13, Tai nghe: 30, Tay cầm: 12 | Top 10 là Bàn phím không dây; vị trí 11–20 là Chuột (thậm chí chuột **có dây** cũng lọt vào vì khớp từ `'dây'`). |
| `"Chuot Razer Khong day Viper V4 Pro Den"` | 95 / 134 | — | Ít hơn 4 kết quả so với có dấu vì MySQL collation mặc định không tự gộp `đ`/`Đ` thành `d`/`D`. |

---

## 3. Phân tích nguyên nhân gốc rễ (Root Cause Analysis)

### Nguyên nhân 1: Dùng phép toán `OR` cho toàn bộ các từ khóa đơn lẻ
Trong `products/views.py` (`_apply_search_query`, dòng 234–249):
```python
for token in tokens:
    search_filters |= (
        Q(name__icontains=token)
        | Q(brand__name__icontains=token)
        | Q(product_code__icontains=token)
    )
```
- Chỉ cần sản phẩm chứa **1 trong các từ** của chuỗi tìm kiếm (ví dụ: `"Pro"`, `"Đen"`, `"Không"`, `"dây"`, `"chuột"`, `"logitech"`) là đã thỏa mãn điều kiện lọc.
- Truy vấn càng dài và chi tiết (như tên đầy đủ một sản phẩm), số lượng token dùng để `OR` càng nhiều, dẫn đến **tập kết quả càng phình to** (lên tới 99/134 sản phẩm).

### Nguyên nhân 2: Sắp xếp mặc định theo tên A–Z (`name-asc`), không có điểm liên quan (Relevance)
Trong `products/views.py` (`search_products`, dòng 433 & 472):
```python
sort_param = request.GET.get('sort', 'name-asc')
...
products_queryset = _apply_listing_sorting(products_queryset, sort_param)
```
- Khi người dùng tìm kiếm từ thanh header (`<form action="/search/">`), URL chỉ truyền `?q=...` mà không truyền `sort`, nên hệ thống luôn sắp xếp theo `ORDER BY name ASC`.
- Theo bảng chữ cái tiếng Việt/ASCII: **`'Bàn phím...'` < `'Chuột...'` < `'Microphone...'` < `'Tai nghe...'` < `'Tay cầm...'`**.
- Hệ quả tất yếu:
  - Tìm `"chuột logitech"`: các sản phẩm `Bàn phím ... Logitech ...` luôn xếp trên `Chuột ... Logitech ...` (vì `'B' < 'C'`).
  - Tìm `"Chuột Razer Không dây Viper V4 Pro Đen"`: mọi bàn phím có chữ `Pro`/`Đen`/`không dây` đều đứng đầu (1–17), rồi đến `Chuột ASUS...`, `Chuột ATK...`, `Chuột Logitech...` trước khi tới `Chuột Razer...` (`'A' < 'L' < 'R'`).

### Nguyên nhân 3: Thiếu trường `category__name` trong điều kiện tìm kiếm
- Hiện tại `_apply_search_query` chỉ tìm trên `name`, `brand__name`, `product_code`.
- Trong database có sản phẩm như `Logitech Pro X2 Superstrike Lightspeed` thuộc danh mục `Chuột` nhưng tên không có chữ `"Chuột"`. Nếu chuyển sang lọc `AND` chặt chẽ mà không tìm thêm trên `category__name`, sản phẩm này sẽ bị **bỏ sót** khi người dùng gõ `"chuột logitech"`.

### Nguyên nhân 4: Chưa xử lý từ ghép và ký tự `đ`/`Đ` trong tiếng Việt
- Tách chuỗi bằng dấu cách làm cụm `"không dây"` vỡ thành `"không"` và `"dây"` — từ `"dây"` khớp cả các sản phẩm `"có dây"`.
- MySQL collation mặc định (`utf8mb4_unicode_ci` / `utf8mb4_general_ci`) coi `ộ == o`, `á == a`, nhưng **không coi `đ == d`**, nên tìm `"den"` không khớp `"Đen"`, tìm `"khong day"` không khớp `"Không dây"`.

### Nguyên nhân 5 (Phụ): Còn sót lệnh `print()` debug trong view
- Tại `products/views.py` dòng 451–454 và 462 vẫn còn các lệnh `print(search_query)`, `print(search_queryset.query)`, `print(search_queryset.count())`, `print(attribute_filters)` chạy ở mỗi request tìm kiếm.

---

## 4. Giải pháp đề xuất

### Giải pháp 1: Lọc `AND` ưu tiên + Fallback mềm & Chấm điểm liên quan (Relevance Ranking) — *Khuyến nghị triển khai ngay*

Giải pháp này dùng thuần Django ORM (`Q`, `Case`, `When`, `Value`, `IntegerField`), không cần cài đặt thêm dịch vụ ngoài, phù hợp quy mô dữ liệu hiện tại và dễ kiểm soát.

1. **Chuẩn hóa từ khóa, giữ cụm từ ghép & từ đồng nghĩa (Synonym Map)**:
   - **Khử trùng lặp & giới hạn số lượng token**: Dùng `list(dict.fromkeys(tokens))` và giới hạn tối đa **8–10 token** để tránh phình câu SQL và chậm truy vấn nếu người dùng dán chuỗi quá dài.
   - **Giữ cụm từ ghép & xử lý từ đồng nghĩa gaming gear**: Nhận diện các cụm phổ biến (`"không dây"`, `"có dây"`, `"bàn phím"`, `"tai nghe"`, `"tay cầm"`) trước khi tách lẻ để không làm vỡ `"không dây"` thành `"dây"` (tránh kéo nhầm hàng `"có dây"`). Kết hợp bảng từ đồng nghĩa nhỏ (`"không dây"` ↔ `"wireless"`, `"chuột"` ↔ `"mouse"`, `"tai nghe"` ↔ `"headset"`, `"bàn phím"` ↔ `"keyboard"`, `"đen"` ↔ `"black"`, `"trắng"` ↔ `"white"`) để không bỏ sót sản phẩm đặt tên tiếng Anh như `Logitech G Pro 2 Lightspeed Wireless`.

2. **Mở rộng trường tìm kiếm mỗi token/cụm**:
   Mỗi term (và các từ đồng nghĩa của nó) được tìm trên `(name, brand__name, category__name, product_code)`:
   ```python
   def _term_q(variants):
       q = Q()
       for term in variants:
           q |= (
               Q(name__icontains=term)
               | Q(brand__name__icontains=term)
               | Q(category__name__icontains=term)
               | Q(product_code__icontains=term)
           )
       return q
   ```
   Nhờ thêm `category__name`, sản phẩm `Logitech Pro X2 Superstrike Lightspeed` (thuộc danh mục `Chuột`) vẫn khớp cả `"chuột"` lẫn `"logitech"`.

3. **Chiến lược lọc 2 tầng (Strict `AND` trước, Fallback có ngưỡng tối thiểu)**:
   - **Tầng 1 (Chính)**: Dùng `AND` cho tất cả các term (`queryset.filter(_term_q(t1)).filter(_term_q(t2))...`).
     - Với `"chuột logitech"` -> trả về đúng **8** chuột Logitech (loại bỏ hoàn toàn 36 sản phẩm nhiễu).
     - Với `"Chuột Razer Không dây Viper V4 Pro Đen"` -> trả về đúng **1** sản phẩm mục tiêu.
   - **Tầng 2 (Fallback khi Tầng 1 trả về 0 kết quả)**: Không `OR` toàn bộ (tránh 1/N token làm nhiễu như trước), mà yêu cầu khớp **tối thiểu $\lceil N / 2 \rceil$ term** (đếm số term khớp bằng `Case/When` rồi lọc `matched_terms__gte=min_required`), đồng thời sắp xếp theo `relevance_score`.

4. **Chấm điểm liên quan (`relevance_score`) và chống lỗi `FieldError` khi sort**:
   - Đổi mặc định trong `search_products`: `sort_param = request.GET.get('sort', 'relevance')` (và bổ sung lựa chọn `"Liên quan nhất"` vào `_get_sort_label` và UI dropdown sort của `search_results.html`).
   - Annotate `relevance_score` bằng `Case/When`:
     - Khớp `product_code__iexact=normalized_query`: **+120**
     - Khớp chính xác cả cụm `normalized_query` trong `name` (`name__icontains=normalized_query`): **+100**
     - `name__istartswith=normalized_query`: **+30**
     - Với mỗi term: khớp `name` (+10), khớp `brand__name` (+8), khớp `category__name` (+6)
   - **An toàn cho `_apply_listing_sorting`**: Vì `_apply_listing_sorting` dùng chung cho cả `category_products` (không có `relevance_score`), chỉ chạy `order_by('-relevance_score', '-view_count', 'name')` khi `'relevance_score' in queryset.query.annotations`; nếu chưa có thì fallback về `order_by('name')` (`name-asc`) để tránh `FieldError`.

### Giải pháp 2: Chuẩn hóa tìm kiếm tiếng Việt không dấu (giải quyết triệt để `đ`/`Đ`)

- Tạo thêm trường `search_text` (TextField/CharField có index, sinh tự động khi `Product.save()`) bằng cách thay `đ`/`Đ` -> `d`, bỏ dấu tiếng Việt, ghép `name + brand.name + category.name + product_code`.
- **Chống lệch dữ liệu (stale data)**: Bổ sung signal `post_save` cho `Brand` và `Category` để tự động cập nhật lại `search_text` cho các `Product` liên quan khi admin sửa tên thương hiệu hoặc danh mục; đồng thời kèm **data migration** để điền `search_text` cho toàn bộ 134 sản phẩm hiện có trong DB.
- Khi tìm kiếm, chuẩn hóa cả `search_query` về dạng không dấu tương tự rồi so khớp trên `search_text` (kết hợp vẫn chấm điểm ưu tiên khớp có dấu/chính xác trên `name`).
- Giải quyết triệt để trường hợp người dùng gõ `"chuot razer khong day viper v4 pro den"` không bị mất dấu `đ`.

### Giải pháp 3: Dọn dẹp & Bổ sung kiểm thử tự động

- Xóa các câu lệnh `print(...)` debug tại `products/views.py:451-454, 462`.
- Bổ sung unit test trong `products/tests.py` cho các ca thực tế:
  - Tìm `"chuột logitech"` không được để `Bàn phím Logitech` xếp trên `Chuột Logitech`.
  - Tìm `"Chuột Razer Không dây Viper V4 Pro Đen"` phải đưa sản phẩm này lên vị trí #1.
  - Tìm sản phẩm thuộc danh mục `Chuột` nhưng tên không có chữ `"Chuột"` vẫn phải xuất hiện.
  - Tìm không dấu có chữ `d` thay cho `đ` vẫn ra kết quả.
  - Gọi `_apply_listing_sorting(qs, 'relevance')` trên queryset không có `relevance_score` (như trang danh mục) không bị `FieldError`.

---

## 5. Bảng đối chiếu Trước / Sau (Acceptance Criteria)

| Từ khóa kiểm thử | Trước khi sửa (Hiện tại) | Sau khi sửa (Kỳ vọng đạt được) |
|---|---|---|
| `"chuột logitech"` | **44** kết quả; Top 6 là Bàn phím Logitech; Chuột Logitech bắt đầu ở **#26** (và #39) | **8** kết quả (100% là Chuột Logitech, gồm cả `Logitech Pro X2 Superstrike Lightspeed`); vị trí **#1–#8** |
| `"Chuột Razer Không dây Viper V4 Pro Đen"` | **99** kết quả (17 Bàn phím đứng đầu); sản phẩm mục tiêu ở **#49** | **1** kết quả chính xác; sản phẩm mục tiêu ở **#1** |
| `"chuột logitech không dây"` | **65+** kết quả (lẫn bàn phím, chuột có dây) | Chỉ trả về các chuột Logitech không dây (khớp cả `"Không dây"` lẫn `"Wireless"`), không lẫn hàng có dây |
| `"tai nghe không dây"` | **65** kết quả; Top 10 là Bàn phím, vị trí 11–20 là Chuột (kể cả có dây) | Chỉ trả về Tai nghe không dây/Wireless; vị trí **#1+** đều là Tai nghe |
| `"Chuot Razer Khong day Viper V4 Pro Den"` | **95** kết quả (lệch 4 kết quả do `đ` ≠ `d`), sản phẩm mục tiêu bị vùi lấp | **1** kết quả chính xác ở **#1** (sau khi áp dụng Giải pháp 2) |

---

## 6. Kết quả đo thực tế sau khi triển khai (Nghiệm thu)

- **Kiểm thử tự động**: `python manage.py test products` — **10/10 tests PASS**.
- **Migration trên DB `tg1`**: Đã áp dụng `products.0011_product_search_text` và `products.0012_backfill_product_search_text` (backfill toàn bộ 134 sản phẩm).
- **Kết quả đo thực tế bằng `_apply_search_query` + `_apply_listing_sorting(..., 'relevance')` trên DB `tg1`**:

| Từ khóa kiểm thử | Tổng kết quả | Phân bố danh mục | Kết quả & Thứ hạng thực tế |
|---|---:|---|---|
| `"chuột logitech"` | **8** | `Chuột: 8` | Top 5 đạt `score=164` (`Chuột Logitech ...`), `#6–#7` đạt `score=34`, `#8` là `Logitech Pro X2 Superstrike Lightspeed` (`score=24`). Không còn bàn phím Logitech hay chuột hãng khác. |
| `"Chuột Razer Không dây Viper V4 Pro Đen"` | **1** | `Chuột: 1` | `#1` (`score=214`): `Chuột Razer Không dây Viper V4 Pro Đen`. Loại bỏ 98 sản phẩm nhiễu. |
| `"chuột logitech không dây"` | **3** | `Chuột: 3` | `#1` `Chuột không dây Logitech Signature Comfort M840 L White`, `#2` `Chuột Logitech G Pro 2 Lightspeed Wireless Magenta`, `#3` `Chuột không dây Logitech M331 Silent Black`. Không lẫn hàng có dây. |
| `"tai nghe không dây"` | **14** | `Tai nghe: 14` | 100% là Tai nghe không dây/Wireless (Top 9 `score=156`), không còn Bàn phím hay Chuột có dây. |
| `"Chuot Razer Khong day Viper V4 Pro Den"` | **1** | `Chuột: 1` | `#1` (`score=84`): `Chuột Razer Không dây Viper V4 Pro Đen`. |
