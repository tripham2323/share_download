# ShareDownload — Kho tệp, kết nối LAN và gói phát hành

> **Khi triển khai:** dùng `superpowers:executing-plans` hoặc `superpowers:subagent-driven-development`. Đây là bản kế hoạch để duyệt, không phải lệnh bắt đầu triển khai.

**Mục tiêu:** mở client là biết cách vào kho, thấy đúng bản cần tải, và dùng được bản sao khi một nguồn ngắt.

**Kiến trúc:** tiếp tục dùng PySide6 cho desktop, SDP/TCP cho tải đa nguồn và HTTPS riêng cho quản lý/đồng bộ. S1 giữ vai trò điều phối; S2/S3 tiếp tục phục vụ dữ liệu đã có khi S1 tắt. Phát hành theo mốc trên `feat/share-download-refresh`; mỗi mốc tự dùng và kiểm thử được.

**Căn cứ:** ba ưu tiên đã thống nhất trong cuộc trao đổi nghiên cứu sản phẩm; hành vi hiện tại trong `README.md`, `desktop/client_catalog.py`, `client.py`, `cluster_sync.py` và `file_store.py` trên nhánh refresh.

## Ràng buộc và quyết định

- Giữ Windows portable, launcher Client/Server/Demo, cấu hình hiện tại, khả năng chọn tệp lẻ, tiếp tục tải và xác minh SHA-256. Không thay app bằng web, không chuyển sang RMI, không mở relay/Internet, không thêm tài khoản.
- Hai phương án không chọn: chỉ đổi giao diện (không giải quyết phiên bản), hoặc đóng gói mỗi bản thành ZIP bắt buộc (buộc tải toàn bộ và gộp giới hạn dung lượng vào một tệp). Chọn manifest bất biến tham chiếu từng tệp, giữ tải chọn lọc.
- Kênh SDP vẫn chỉ dành cho LAN tin cậy; phát hiện kho và SHA-256 không xác thực người phát hành hay quyền của người nhận. Không đưa bí mật của kênh quản lý vào hồ sơ nhận hoặc quảng bá LAN.
- Giữ giới hạn 4 GiB/tệp; gói không phải một ZIP, hiện tổng dung lượng riêng. Giữ đồng bộ tùy chọn: **Chỉ máy này** và **Cả cụm** là hai phạm vi công bố rõ ràng.
- Không đưa lịch sử toàn bộ phiên tải, hàng đợi nền, tự tải phiên bản mới hay chỉnh sửa/xóa phiên bản đã công bố vào đợt này.

## Mốc 1 — Kho tệp là màn hình mặc định

**Khu vực:** `desktop/window.py` (điều hướng, chọn tệp), `desktop/client_catalog.py` (đọc hợp nhất danh mục và bề mặt Kho), `desktop/config_form.py` (nguồn cấu hình), `desktop/worker.py` và `client.py` (phân loại phản hồi). Phạm vi test: `tests/test_desktop.py`, `tests/test_client.py`, `tests/test_resume.py`.

- [ ] Chuyển danh mục từ hộp thoại sang trang **Kho tệp**. Điều hướng **Kho tệp · Đang tải · Kết nối**; nhật ký và chi tiết nguồn nằm trong trang **Đang tải**. Kho hiển thị tên tệp, dung lượng, số nguồn khớp và trạng thái; ô tìm không phân biệt hoa/thường, mặc định sắp theo tên. Chọn dòng → **Tải tệp…** → xác nhận nơi lưu → dùng luồng hiện có. Không tạo bộ tải thứ hai; giữ chọn tệp thủ công trong **Kết nối**.
- [ ] Mở Kho và làm mới bất đồng bộ. Chưa cấu hình: **Kết nối kho**. Kho trả danh mục rỗng: **Chưa có tệp được công bố**. Tất cả nguồn lỗi: **Không kết nối được — Thử lại**; nếu còn dữ liệu lần trước trong phiên thì đánh dấu cũ, không trình bày nó như trạng thái online. Nếu chỉ một phần nguồn trả lời, hiển thị dữ liệu đã nhận và cảnh báo rằng danh mục có thể chưa đầy đủ.
- [ ] Giữ mã lỗi có cấu trúc từ SDP: `FILE_NOT_FOUND` là **Máy đang chạy, chưa có tệp**, timeout/từ chối TCP là **Không kết nối được**, phản hồi không đúng giao thức là **Phản hồi không hợp lệ**, hash khác là **Khác bản**. Không suy luận “firewall” chỉ từ timeout. Tệp lẻ không có đa số metadata tiếp tục bị chặn như hiện tại. Dữ liệu checkpoint cũ không bị sửa bởi thao tác duyệt/đổi kho.
- [ ] Thiết kế theo Taste hướng app màn hình làm việc: bảng là vùng chính, thanh tên kho và hành động ở trên, một màu nhấn, trạng thái có chữ không chỉ có màu. Không KPI, chart hay thẻ trang trí. Khi triển khai, chụp cửa sổ Qt thật trước/sau ở 100% và 125%, thử bàn phím và chiều rộng tối thiểu công bố.
- [ ] Nghiệm thu: client mở thẳng vào Kho trên cấu hình cũ; máy trống, máy offline, phản hồi sai và cùng tên khác hash hiển thị khác nhau; đang đọc danh mục vẫn chuyển tab được; làm mới muộn từ kho A không ghi đè kho B; tệp lẻ vẫn tải đúng và `.part` vẫn tiếp tục được.

## Mốc 2 — Kết nối LAN không cần sửa JSON bằng tay

**Khu vực:** `server_app.py` (chọn địa chỉ/hiện trạng thái server, xuất hồ sơ), `desktop/config_form.py`, `desktop/window.py` (tìm kho, xem trước và lưu), mô-đun mới riêng cho discovery (quyết định tên khi triển khai). Phạm vi test: `tests/test_desktop.py`, `tests/test_server_desktop.py` và test discovery bằng gói dữ liệu giả lập, không phụ thuộc multicast của CI.

- [ ] Tách hai đường **Dùng thử trên máy này** (Demo và loopback) và **Kết nối kho LAN**. Trên server, khi chỉ bind `127.0.0.1`, hiện **Chỉ dùng trên máy này** và không quảng bá. Khởi động LAN là thao tác rõ ràng, chọn giao diện mạng; không tự đổi firewall, không bắt buộc bind mọi card mạng.
- [ ] Cho server xuất **hồ sơ kết nối của client** từ cấu hình địa chỉ hiện có: tên kho, ID ổn định nếu có, nhãn nút, địa chỉ và cổng tải. Không chứa token, khóa hay lời mời gia nhập cụm. Client cho mở hồ sơ hoặc nhập `IP:cổng`, thử kết nối và xác nhận trước khi lưu. Hồ sơ cũ tiếp tục mở được; lỗi nhập/cấu hình không ghi đè hồ sơ đang chạy.
- [ ] Thêm tìm kho bằng mDNS/DNS-SD khi server bật công bố trong LAN. Quảng bá chỉ định danh, tên và địa chỉ/cổng tải, không quảng bá danh sách tệp. Nhóm nguồn theo ID kho đã cấu hình, không theo tên hiển thị; kho chưa cấu hình ID cụm hiển thị riêng. Kiểm tra bằng SDP sau khi tìm thấy và không tự kết nối hoặc ghi đè hồ sơ dựa trên quảng bá. Nếu multicast không qua được, nút **Nhập địa chỉ / Mở hồ sơ** luôn có sẵn; hai cách này vẫn cần máy thật sự kết nối TCP được.
- [ ] Nghiệm thu: hai kho trùng tên không trộn server; server loopback không xuất hiện trên LAN; hồ sơ không lộ thông tin quản trị; phát hiện bị chặn vẫn kết nối được bằng địa chỉ trên một mạng cho phép TCP; địa chỉ cũ và discovery lỗi hiển thị cách thử khác; máy rớt sau khi discovery không bị tính là nguồn tải khả dụng. Kiểm tra thật trên Windows với ít nhất hai máy trước khi đưa mốc này vào bản portable.

## Mốc 3 — Gói phát hành có phiên bản, tải chọn lọc

**Khu vực:** `server_app.py` (soạn gói), `file_store.py` và `cluster_sync.py` (lưu bất biến, công bố, kéo và xác nhận), `protocol.py` và `server.py` (đọc danh mục/manifest gói có phân trang, không đổi lệnh tải tệp cũ), `desktop/client_catalog.py`, `desktop/window.py`, `client.py` (chọn tệp, khóa kỳ vọng tải). Phạm vi test: `tests/test_file_store.py`, `tests/test_cluster_sync.py`, `tests/test_server.py`, `tests/test_desktop.py`, `tests/test_resume.py`.

- [ ] Trên server: **Tạo gói…** → đặt tên, phiên bản (duy nhất trong gói), ghi chú và chọn nhiều tệp → xem từng dung lượng, tổng dung lượng và phạm vi → **Công bố**. Giữ tên tệp hiển thị nhưng mỗi mục có tên truyền nội bộ ổn định theo gói, phiên bản và mục; dành riêng namespace để tệp lẻ không đè lên. Từ chối tên đầu ra trùng trên Windows, kể cả chỉ khác chữ hoa/thường. Không ghi đè bản đã công bố; lỗi hết dung lượng được báo rõ.
- [ ] Manifest chứa ID kho/gói/bản, nhãn phiên bản, thời điểm công bố, ghi chú và danh sách tên hiển thị, định danh tải, dung lượng, SHA-256. Công bố chỉ khi mọi tệp ở nguồn đã xác minh; bản nháp/đang nhập không hiện trong danh mục. Với phạm vi cụm, S1 công bố và S2/S3 nhận qua kênh hiện có, xác minh toàn bộ rồi mới hiện gói ở node đó và xác nhận. Không cho nạp lại bản nháp dưới tên của một phiên bản đã công bố; thử lại yêu cầu đã thành công trả cùng kết quả nếu nội dung khớp. Bản đã xác minh ở S2/S3 độc lập phục vụ manifest và tệp khi S1 tắt.
- [ ] Trên client: Kho có **Gói phát hành** và **Tệp lẻ**. Mở gói thấy bản công bố gần nhất theo thời điểm từ kho, danh sách bản cũ, ghi chú và tệp. Hai nút **Tải cả gói** và **Tải tệp đã chọn**. Tải tuần tự từng tệp, mỗi tệp vẫn chia chunk qua nhiều nguồn; dùng thư mục riêng theo gói/bản, không ghi đè bản khác. Tệp đã có và khớp hash được bỏ qua khi chạy lại; tệp đang dở tiếp tục từ checkpoint đúng danh tính. Các tệp hoàn tất vẫn được giữ khi tệp sau lỗi; không báo gói hoàn tất nếu còn tệp lỗi. Không thêm scheduler tải nền.
- [ ] Khi bắt đầu hay tải tiếp, khóa định danh và SHA-256 theo manifest đã chọn, chỉ dùng nguồn khớp. Quy tắc đa số cho tệp lẻ không được thay hash của gói. Nếu hai nguồn báo cùng ID bản nhưng manifest khác nhau, báo xung đột và không tự chọn; nếu mất tất cả nguồn khớp, dừng và giữ dữ liệu đã kiểm tra. Tách **bản sao đã xác nhận** (server) khỏi **nguồn dùng được lúc kiểm tra** (client); không biến một ACK cũ thành trạng thái online.
- [ ] Nghiệm thu: v1 và v2 có cùng `config.dat` nhưng nội dung khác; chọn v1 không đổi sang v2 khi v2 xuất hiện. Mất nguồn giữa phiên vẫn tải tiếp từ nguồn hợp lệ; một phiên bản chưa nhận đủ tệp không hiện trên node đang kéo; “Chỉ máy này” không lan qua cụm; mất S1 chặn công bố mới nhưng không ngăn tải gói cũ từ bản sao đã hoàn tất. Chạy lại sau lỗi không tải lại tệp đã xác minh. Tệp lẻ/cấu hình cũ vẫn dùng được; nếu server cũ chưa hỗ trợ gói, chỉ báo phần gói không khả dụng thay vì coi cả server offline.

## Kiểm chứng và bàn giao khi triển khai

- Sau mỗi mốc, chạy các test liệt kê cho mốc đó, kiểm tra giao diện Qt thật và cập nhật hướng dẫn liên quan. Chỉ commit/push trên nhánh refresh khi được yêu cầu bắt đầu triển khai; không merge `main` cùng lúc.
- Nghiệm thu cuối trên 3 máy server + một client: công bố gói, đợi bản sao, tải một bản cụ thể, tắt một nguồn đang truyền, xác minh toàn bộ tệp hoàn tất và đúng SHA-256; sau đó tắt S1 và thử tải một gói cũ từ bản sao. Demo localhost không thay phép thử này.
- Kiểm tra bản Windows portable trên máy không cài Python: Client/Server/Demo vẫn mở, cấu hình và dữ liệu cũ không mất. Hướng dẫn ghi rõ tải ZIP chạy Windows, không tải ZIP mã nguồn; chưa đo thì không cam kết tăng tốc.
