# Kế hoạch Triển khai Cải tiến Chức năng Tìm kiếm Sản phẩm

Tài liệu này cụ thể hóa các giải pháp từ <ref_file file="F:\KhoaLuanTotNghiep_TechGear\01\Website_GearCN_TLCN\plan_md\SEARCH_ANALYSIS_REPORT.md" /> thành lộ trình triển khai chi tiết theo từng giai đoạn, kèm danh sách file tác động, kịch bản kiểm thử và tiêu chí nghiệm thu.

---

## Tổng quan phạm vi & File tác động

| Thành phần | File liên quan | Mục đích thay đổi |
|---|---|---|
| Logic tìm kiếm & chấm điểm | `products/search.py` *(mới)* hoặc `products/views.py` | Tách logic chuẩn hóa, synonym, lọc 2 tầng, `relevance_score` |
| View & Sorting | `products/views.py` | Dùng logic mới trong `_apply_search_query`, bảo vệ `_apply_listing_sorting`, đổi default sort trang search sang `'relevance'`, xóa debug `print()` |
| Template UI | `products/templates/products/_listing_content.html` | Hiển thị option `"Liên quan nhất"` (`data-sort="relevance"`) khi đang ở trang tìm kiếm (`search_query`) |
| Model & Migration *(Giai đoạn 2)* | `products/models.py`, `products/migrations/...` | Thêm `Product.search_text`, schema migration & data migration backfill |
| Signals *(Giai đoạn 2)* | `products/signals.py` *(mới)*, `products/apps.py` | Cập nhật lại `Product.search_text` khi `Brand` hoặc `Category` đổi tên |
| Kiểm thử | `products/tests.py` | Bổ sung unit test cho tất cả edge case & acceptance criteria |
| Báo cáo | `plan_md/SEARCH_ANALYSIS_REPORT.md` | Cập nhật kết quả đo thực tế Sau khi triển khai vào bảng Trước / Sau |

---

## Giai đoạn 1: Cải tiến Lõi Tìm kiếm & Xếp hạng Liên quan (Pure Django ORM)

> **Mục tiêu**: Giải quyết ngay 2 lỗi cốt lõi (`"chuột logitech"` và `"Chuột Razer Không dây Viper V4 Pro Đen"`) mà chưa cần thay đổi schema database.

### Bước 1.1. Xây dựng bộ phân tích từ khóa & từ đồng nghĩa (`products/search.py`)
1. **Chuẩn hóa chuỗi đầu vào**:
   - Gom khoảng trắng thừa (`' '.join((query or '').split())`), chuyển chữ thường để xử lý nội bộ.
2. **Nhận diện cụm từ ghép (cả có dấu & không dấu) trước khi tách token**:
   - Định nghĩa danh sách cụm từ ghép ưu tiên gồm cả bản có dấu và không dấu:
     `COMPOUND_PHRASES = ('không dây', 'khong day', 'có dây', 'co day', 'bàn phím', 'ban phim', 'tai nghe', 'tay cầm', 'tay cam')`
   - Trích xuất các cụm từ ghép theo ranh giới từ (`\b...\b`, ưu tiên cụm dài trước) trước khi `.split()` phần còn lại theo dấu cách (ví dụ `"chuot khong day"` vẫn giữ nguyên `'khong day'`, không bị vỡ thành `'khong'` và `'day'`).
3. **Khử trùng lặp & giới hạn số lượng term**:
   - Dùng `list(dict.fromkeys(terms))[:10]` để giữ thứ tự, loại trùng và giới hạn tối đa **10 term** (tránh phình câu SQL khi người dùng paste đoạn văn bản dài).
4. **Ánh xạ từ đồng nghĩa (Synonym Map)**:
   - Định nghĩa nhóm từ đồng nghĩa hai chiều cho gaming gear:
     - `{'không dây', 'khong day', 'wireless'}`
     - `{'có dây', 'co day', 'wired'}`
     - `{'chuột', 'chuot', 'mouse'}`
     - `{'bàn phím', 'ban phim', 'keyboard'}`
     - `{'tai nghe', 'headset', 'headphone'}`
     - `{'đen', 'den', 'black'}`
     - `{'trắng', 'trang', 'white'}`
   - Với mỗi term, tạo tập `variants` gồm chính term đó + các từ đồng nghĩa (nếu có).

### Bước 1.2. Áp dụng chiến lược lọc 2 tầng & mở rộng `category__name`
1. **Hàm `_build_term_q(variants)`**:
   - Mỗi term khớp khi bất kỳ biến thể nào xuất hiện trong:
     - `name__icontains`
     - `brand__name__icontains`
     - `category__name__icontains` *(khắc phục trường hợp sản phẩm thiếu tên danh mục trong `name` như `Logitech Pro X2 Superstrike Lightspeed`)*
     - `product_code__icontains`
2. **Tầng 1 (Strict `AND`)**:
   - Áp dụng lần lượt `.filter(_build_term_q(variants))` cho toàn bộ các term.
   - Nếu `queryset.exists()` (hoặc `count() > 0`): dùng kết quả Tầng 1.
3. **Tầng 2 (Fallback mềm có ngưỡng tối thiểu) & chống trùng dòng**:
   - Chỉ chạy khi Tầng 1 trả về **0 kết quả** và số term $N \ge 2$.
   - Annotate `matched_terms_count` bằng tổng các `Case(When(_build_term_q(variants), then=1), default=0, output_field=IntegerField())`.
   - Tính ngưỡng tối thiểu: `min_required = math.ceil(len(terms) / 2)`.
   - Lọc `matched_terms_count__gte=min_required` (thay vì `OR` toàn bộ `1/N`).
   - Đảm bảo `.distinct()` trên queryset trả về (đặc biệt khi `search_products` kết hợp thêm `attribute_filters` lọc qua quan hệ nhiều-nhiều/1-nhiều) để `matched_terms_count` và phân trang không bị lặp sản phẩm.

### Bước 1.3. Chấm điểm liên quan (`relevance_score`) & cập nhật `views.py`
1. **Annotate `relevance_score`** trong `_apply_search_query(queryset, search_query)`:
   - `product_code__iexact=normalized_query` -> `+120`
   - `name__icontains=normalized_query` -> `+100`
   - `name__istartswith=normalized_query` -> `+30`
   - Với mỗi term (`variants`), gộp toàn bộ `variants` của term đó vào **một** điều kiện `When(Q(field__icontains=v1) | Q(field__icontains=v2), then=...)` cho từng trường để tránh cộng đúp điểm (ví dụ sản phẩm có cả `"chuột"` lẫn `"mouse"` trong tên chỉ được cộng 1 lần):
     - Khớp `name` -> `+10`
     - Khớp `brand__name` -> `+8`
     - Khớp `category__name` -> `+6`
2. **Cập nhật `_apply_listing_sorting(queryset, sort_param)`** (`products/views.py:209`):
   - Nếu `sort_param == 'relevance'`:
     - Kiểm tra `'relevance_score' in queryset.query.annotations`.
     - Nếu có: `return queryset.order_by('-relevance_score', '-view_count', 'name')`.
     - Nếu không (ví dụ gọi từ `category_products`): fallback `return queryset.order_by('name')` để chống `FieldError`.
3. **Cập nhật `_get_sort_label`** (`products/views.py:189`):
   - Thêm `'relevance': 'Liên quan nhất'`.
4. **Cập nhật `search_products`** (`products/views.py:429`):
   - Đổi mặc định `sort_param = request.GET.get('sort', 'relevance')`.
   - Xóa các lệnh `print(...)` debug tại dòng 451–454 và 462.

### Bước 1.4. Cập nhật UI Sort Dropdown (`products/templates/products/_listing_content.html`)
- Tại `.filterbar-sort-menu` (dòng 140–145), thêm option:
  ```html
  {% if search_query %}
      <button class="filterbar-dropdown-item dropdown-item" data-sort="relevance">Liên quan nhất</button>
  {% endif %}
  ```
- Đảm bảo trang danh mục (`category_products.html`) không bị hiển thị nhầm option `"Liên quan nhất"`.

---

## Giai đoạn 2: Chuẩn hóa Tiếng Việt Không dấu (`search_text`) & Đồng bộ Dữ liệu

> **Mục tiêu**: Giải quyết triệt để trường hợp gõ không dấu có `d` thay cho `đ`/`Đ` (như `"chuot razer khong day viper v4 pro den"`).

### Bước 2.1. Thêm hàm chuẩn hóa & trường `Product.search_text`
1. Trong `products/models.py`:
   - Thêm helper `normalize_search_text(text)`:
     - Thay `đ` -> `d`, `Đ` -> `D`.
     - Dùng `unicodedata.normalize('NFKD', ...)` loại bỏ dấu thanh/dấu phụ, chuyển lowercase, gom khoảng trắng.
   - Thêm trường vào model `Product`:
     `search_text = models.TextField(blank=True, default='')`
   - Thêm method `build_search_text()` trên `Product` ghép từ `(self.name, self.brand.name if self.brand else '', self.category.name if self.category else '', self.product_code)` qua `normalize_search_text(...)`.
   - Gọi `self.search_text = self.build_search_text()` trong `Product.save()` trước `super().save(...)`, nhưng **tối ưu theo `update_fields`**:
     - Chỉ tính lại `self.search_text` khi `update_fields is None` hoặc `set(update_fields) & {'name', 'brand', 'brand_id', 'category', 'category_id', 'product_code'}` khác rỗng (tránh chạy thừa khi gọi `product.save(update_fields=['view_count'])`).
     - Nếu `update_fields` khác `None` và có tính lại `search_text`, nhớ thêm `'search_text'` vào `update_fields` để DB được cập nhật.

### Bước 2.2. Chống stale data bằng Signals (`products/signals.py`)
1. Tạo `products/signals.py` lắng nghe `post_save` của `Brand` và `Category`:
   - Khi `Brand` lưu lại (đổi tên): query các `Product` thuộc `brand=instance` với `.select_related('brand', 'category')` (tránh N+1 query), tính lại `search_text` và lưu bằng `bulk_update(..., ['search_text'])`.
   - Khi `Category` lưu lại (đổi tên): query các `Product` thuộc `category=instance` với `.select_related('brand', 'category')`, tính lại `search_text` và lưu bằng `bulk_update(..., ['search_text'])`.
2. Đăng ký signal trong `products/apps.py` (`ready()`).

### Bước 2.3. Tạo Migration & Backfill dữ liệu
> **Lưu ý quy tắc dự án**: Luôn hỏi xác nhận người dùng trước khi chạy `python manage.py migrate`.
1. Chạy `makemigrations products` tạo schema migration cho `Product.search_text`.
2. Tạo thêm data migration (hoặc gộp trong migration kế tiếp) dùng `RunPython` để điền `search_text` cho toàn bộ **134** sản phẩm hiện có trong database:
   - Do `apps.get_model('products', 'Product')` trong migration là historical model (không có method `build_search_text()`), phải gọi trực tiếp helper `normalize_search_text(...)` kết hợp `.select_related('brand', 'category')` và `bulk_update(..., ['search_text'])`.
3. Xin xác nhận người dùng và chạy `python manage.py migrate`.

### Bước 2.4. Tích hợp `search_text` vào `products/search.py`
- Trong `_build_term_q(variants)`: ngoài `name__icontains`, `brand__name__icontains`, `category__name__icontains`, `product_code__icontains`, bổ sung `search_text__icontains=normalize_search_text(term)` cho mỗi biến thể.
- Giữ nguyên cơ chế chấm điểm `relevance_score` ưu tiên khớp chính xác trên `name` và `product_code`.

---

## Giai đoạn 3: Kiểm thử Tự động, Kiểm thử Thực tế & Cập nhật Báo cáo

### Bước 3.1. Bổ sung Unit Test trong `products/tests.py`
Viết test case độc lập kiểm tra:
1. `"chuột logitech"` -> tất cả kết quả đều là chuột Logitech, không có bàn phím Logitech đứng trước.
2. `"Chuột Razer Không dây Viper V4 Pro Đen"` -> sản phẩm mục tiêu đứng vị trí `#1`.
3. Sản phẩm thuộc danh mục `Chuột` nhưng tên không có chữ `"Chuột"` (ví dụ `Logitech Pro X2 Superstrike Lightspeed`) vẫn xuất hiện khi tìm `"chuột logitech"`.
4. Từ đồng nghĩa: tìm `"chuột logitech không dây"` vẫn ra các mẫu ghi `Wireless` trong tên, và không kéo theo chuột có dây.
5. Tìm không dấu với chữ `d` thay `đ` (`"chuot razer khong day viper v4 pro den"`) vẫn trả về đúng sản phẩm ở `#1`.
6. Fallback Tầng 2: truy vấn có 1 từ sai/không khớp vẫn trả về sản phẩm khớp $\ge \lceil N/2 \rceil$ term, xếp theo điểm liên quan.
7. An toàn `_apply_listing_sorting(qs, 'relevance')` khi `qs` chưa annotate `relevance_score` (không văng `FieldError`).
8. Giới hạn token: truy vấn dài 20+ từ không gây lỗi và bị giới hạn tối đa 10 term.

### Bước 3.2. Chạy kiểm thử & đo đạc trên dữ liệu thực tế
1. Chạy `python manage.py test products` — đảm bảo 100% test pass (bao gồm các test cũ và test mới).
2. Tạo script tạm `.tmp_verify_search.py` (chỉ đọc/SELECT) chạy lại đúng 5 truy vấn trong bảng Acceptance Criteria trên database `tg1` và ghi nhận:
   - Tổng số kết quả trả về.
   - Thứ tự Top 10 & vị trí chính xác của sản phẩm mục tiêu.
3. Xóa `.tmp_verify_search.py` sau khi hoàn tất.

### Bước 3.3. Cập nhật báo cáo `plan_md/SEARCH_ANALYSIS_REPORT.md`
- Bổ sung mục **Kết quả đo thực tế sau khi triển khai** vào `plan_md/SEARCH_ANALYSIS_REPORT.md`, đối chiếu số liệu thực tế với cột "Trước khi sửa" trong bảng Acceptance Criteria để nghiệm thu hoàn chỉnh.
