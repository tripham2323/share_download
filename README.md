# Share Download

Chương trình tải đồng thời một tệp từ nhiều máy chủ bằng Python và TCP. Máy khách chia tệp thành các chunk, phân phối chunk động cho S1, S2, S3, ghép dữ liệu theo đúng offset và xác minh SHA-256 trước khi công bố tệp kết quả.

## Mở nhanh — Windows x64

**Có bộ portable:** giải nén nguyên thư mục `ShareDownload` và giữ `_internal`. Mở
`ShareDownload-Demo.exe` để chạy S1/S2/S3 trong ba tab với ba kho riêng. Đợi `config.dat`
được xác nhận trên cả ba node, rồi mở `ShareDownload-Client.exe`. Trong **Kho tệp**, chọn
`config.dat`, bấm **Tải tệp…** và chọn nơi lưu. Không cần cài Python.
Trong **Đang tải → Phòng lab mạng…**, có thể thử chuyển nguồn khi S3 ngắt, làm chậm S2,
mô phỏng mất phản hồi TCP hoặc so thời gian tải từ một nguồn và ba nguồn.
`ShareDownload-Server.exe` dùng khi chạy một node trên mỗi máy.
Tải artifact `ShareDownload-Windows-x64` từ lần chạy thành công của workflow
[Windows portable](https://github.com/tripham2323/share_download/actions/workflows/windows-portable.yml).

**Chạy từ mã nguồn:** cài một lần `python -m pip install -r requirements-desktop.txt`, rồi double-click
`Run Demo.cmd`, `Run Client.cmd` hoặc `Run Server.cmd`. Có thể dùng `.venv` tại gốc repo.
Trên nền tảng khác, chạy `python launcher.py demo|client|server` (chọn một chế độ).

**Tạo bộ portable:** trên Windows x64, chạy `python -m pip install -r requirements-portable.txt`
rồi `python build_portable.py`. Chép **cả** `dist/ShareDownload` sang máy đích. Cấu hình,
tệp tải và `server-data/` được ghi ngoài `_internal`; đặt bundle trong thư mục bạn có quyền ghi.
Không phân phối lại thư mục runtime đã chứa tệp, credential hay log.

### Thiết lập ba máy LAN

1. Trên mỗi server, mở app và chọn đúng vai trò S1, S2 hoặc S3. Trong **Hồ sơ địa chỉ LAN**,
   điền IP LAN và cổng của ba máy, xuất hồ sơ công khai và nhập cùng hồ sơ trên các máy khác.
   Chọn **Áp dụng máy này** trên mỗi server.
2. Nếu cần đồng bộ, trên S1 chọn **Tạo cụm…** với IPv4/DNS ổn định mà S2/S3 truy cập được
   và cổng HTTPS riêng (mặc định `5100`). Xuất lời mời riêng cho từng S2/S3 và nhập đúng máy.
   Lời mời chứa thông tin xác thực; không chia sẻ với C1, không commit và xóa bản chuyển giao
   sau khi đã nhập. Nếu chỉ chia sẻ cục bộ, bỏ qua bước này.
3. Cho phép TCP cổng tải vào từng server trong mạng tin cậy; khi bật đồng bộ, cho phép thêm
   TCP cổng HTTPS vào **S1** từ các node. Không tắt firewall hoặc chuyển tiếp cổng ra Internet.
   Trên từng node, chọn **Bật phục vụ**. Bind `127.0.0.1` chỉ dùng trên cùng một máy.
4. Chọn **Thêm tệp…** và phạm vi. **Chỉ máy này** không tạo bản sao; **Phát hành cho cả cụm**
   gửi vào S1 và các node còn lại tự kéo. Không ghi đè cùng tên khác hash: đặt tên mới.
   Thử kết nối bằng ứng dụng hoặc `Test-NetConnection <IP> -Port <cổng>`.
5. C1 mở **Kho tệp → Kết nối kho…**. Tìm kho trong LAN, mở hồ sơ công khai,
   hoặc nhập `IP:cổng`. Chọn **Kiểm tra kết nối → Dùng kho này** để lưu. Nếu
   không tự tìm thấy, thử địa chỉ trực tiếp. Muốn tự tìm được server, chọn
   một IPv4 LAN cụ thể trên server và bật **Cho phép client tìm kho trong LAN**.

Nếu S1 mất kết nối, các bản sao đã xác minh vẫn phục vụ; phát hành mới cần S1.
Chỉ số `3/3` là ba bản sao đã xác nhận SHA-256, **không** phải ba node hiện online.
SDP phục vụ tải trên LAN tin cậy; kênh phát hành riêng dùng TLS và lời mời theo node.
Giới hạn mỗi tệp nhập kho là 4 GiB.

### Công bố gói có phiên bản

Trên server, chọn **Tạo gói…**, điền tên, phiên bản và ghi chú, rồi chọn hoặc kéo
thả các tệp. Chọn **Cả cụm** để S1 điều phối sao chép; bỏ chọn để chỉ lưu trên
máy hiện tại. Gói đã công bố không bị ghi đè. Bảng **Gói phát hành** hiển thị
số máy xác nhận bản sao, không phải số máy đang online.

Trên client, mở **Kho tệp → Gói phát hành**, chọn phiên bản, rồi **Tải cả gói**
hoặc **Tải tệp đã chọn**. Chọn **Chỉ thêm vào hàng đợi** để lưu tác vụ mà chưa chạy.
Để cập nhật từ bản đã tải, bật **Dùng lại tệp từ thư mục của bản trước** rồi chọn
thư mục chứa các tệp cũ. Ứng dụng báo số tệp có thể dùng lại và dung lượng cần tải;
chỉ dùng lại tệp khớp SHA-256 và không chỉnh sửa bản cũ.
 
Chọn **Chia sẻ QR…** để sao chép liên kết hoặc lưu ảnh QR. Người nhận dán nội dung
quét được vào **Kho tệp → Gói phát hành → Mở liên kết…**, kiểm tra địa chỉ rồi xác nhận
kết nối. Liên kết ghim đúng phiên bản và SHA-256 manifest, chỉ dùng khi người nhận
truy cập được các địa chỉ LAN đó. Liên kết không chứa thông tin xác thực của cụm.
 
### Hàng đợi và lịch sử tải
 
Mở **Phiên tải** để chạy hàng đợi, dừng tác vụ hiện tại hoặc tiếp tục / thử lại.
Một tác vụ chạy tại một thời điểm; các nguồn trong tác vụ vẫn truyền song song.
**Đang tải → Thêm vào hàng đợi** lưu tệp lẻ để chạy sau. Khi mở lại ứng dụng,
tác vụ từng chạy được đánh dấu **Đã dừng**; tiếp tục từ các chunk đã xác minh,
không tự khởi chạy. Tab **Lịch sử** giữ đường dẫn, lỗi và SHA-256 (tệp lẻ hoặc
manifest gói). Cơ sở dữ liệu `transfer-queue.sqlite3` nằm cạnh ứng dụng và chứa
đường dẫn cục bộ; không chia sẻ cùng bộ portable.

## Tính năng

- Chọn tệp từ danh mục và tải đồng thời từ các server có cùng phiên bản.
- Tự thích nghi với băng thông khác nhau: server nhanh hoàn thành nhiều chunk hơn.
- TCP xử lý mất gói, sắp xếp lại dữ liệu và truyền lại.
- SHA-256 cho từng chunk và toàn bộ tệp.
- Bản đồ tải desktop theo vị trí chunk: nguồn đang tải/đã tải, chunk đưa lại vào hàng đợi và chunk xác minh từ checkpoint.
- Phòng lab desktop chạy trên loopback với tệp mẫu 4 MiB; không dùng cấu hình, dữ liệu hay máy chủ LAN của bạn.
- Một phiên tải cho mỗi đường dẫn đích. Mặc định giữ nguyên tệp đã có; xác nhận ghi đè trên desktop hoặc thêm `--overwrite` khi chạy CLI.
- Tiếp tục tải bằng các server còn lại khi một server ngắt kết nối.
- Phát hiện server chứa phiên bản file khác.
- Chạy được trên localhost, VMware và nhiều máy thật.
- CLI tải qua TCP chỉ cần Python standard library. GUI dùng PySide6; đồng bộ server dùng `cryptography`.

## Yêu cầu khi chạy CLI hoặc từ mã nguồn

- Python 3.11 trở lên.
- Để tải đa nguồn, các server cần có bản sao cùng tên, kích thước và SHA-256.
- Khi chạy trên nhiều máy, client phải kết nối được tới địa chỉ IP và TCP port của từng server.

Kiểm tra Python:

```bash
python --version
```

## Kiến trúc

```text
                        TCP
                 ┌───────────── S1
                 │
C1 + Chunk Queue ├───────────── S2
                 │
                 └───────────── S3
```

Client thực hiện:

1. Lấy metadata từ các server: tên file, kích thước và SHA-256.
2. Chọn nhóm server có cùng phiên bản file.
3. Chia file thành các chunk, mặc định 256 KiB.
4. Chạy một worker TCP cho mỗi server.
5. Ghi chunk vào đúng offset trong file `.part`.
6. Tính SHA-256 toàn file.
7. Chỉ đổi tên `.part` thành file đích khi hash hợp lệ.

Mỗi thông điệp TCP gồm:

```text
4 byte độ dài header | JSON header | binary payload
```

## Cấu trúc dự án

```text
share_download/
├── client.py               # Tải đồng thời đa luồng, lập lịch chunk, hỗ trợ --visual & --resume
├── server.py               # Phục vụ metadata và vùng byte của file qua TCP socket
├── protocol.py             # Đóng khung thông điệp TCP (4-byte length prefix + JSON + binary)
├── scheduler.py            # Quản lý hàng đợi và lập lịch phân phối chunk thích nghi động
├── file_utils.py           # Pre-allocation file .part, băm SHA-256 và atomic rename publish
├── checkpoint.py           # Ghi checkpoint bền vững, xác minh lại hash trên đĩa khi resume
├── dashboard.py            # Terminal Live Dashboard trực quan hóa băng thông và chunk map
├── desktop_app.py          # Ứng dụng Desktop GUI bằng PySide6
├── desktop/                # Các thành phần giao diện người dùng Desktop (window, form, summary)
├── tools/                  # Bộ công cụ giả lập mạng và demo thực nghiệm
│   ├── simulate.py         # Script demo trực quan tự động (failover, nghẽn mạng, rớt gói)
│   └── simulator/          # TokenBucket rate limiter và proxy router trung chuyển
├── docs/                   # Tài liệu thiết kế, đặc tả và cẩm nang đồ án
│   ├── PROTOCOL.md         # Đặc tả giao thức truyền thông tầng ứng dụng chuẩn RFC
│   ├── defense_guide.md    # Cẩm nang vấn đáp và kịch bản bảo vệ đồ án
│   └── test_plan.md        # Kế hoạch kiểm thử và nghiệm thu chi tiết
├── client_config.json      # File cấu hình mẫu sẵn sàng kết nối 3 máy chủ
└── tests/                  # Bộ kiểm thử toàn diện Unit, Integration và E2E Matrix
    └── e2e/test_matrix.py  # Ma trận 6 kịch bản kiểm thử E2E tự động
```

## Giao diện desktop trên C1

CLI vẫn chạy độc lập, không cần cài Qt. Trên Windows PowerShell, cài riêng giao diện:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-desktop.txt
python desktop_app.py
```

Trên Linux/macOS, dùng `source .venv/bin/activate` thay lệnh kích hoạt PowerShell.
Ứng dụng nạp `client_config.json` nếu có, nếu không nạp `client_config.example.json`.
Vào cấu hình nguồn để sửa tên/IP/port, chọn tệp, nơi lưu và tùy chọn nâng cao; có thể nhập/xuất JSON.
Đường dẫn `output` tương đối được tính từ thư mục chứa file cấu hình.
Tra danh mục từ server để chọn tệp, hoặc nhập tên thủ công với server đời cũ.
Giao diện truy vấn metadata và tải ngoài luồng UI, thể hiện tốc độ, byte/chunk từng nguồn, tiến độ, ETA,
log chuyển chunk và kết quả SHA-256. **Báo cáo phiên tải** có nút sao chép hash và mở thư mục kết quả;
biểu đồ chỉ vẽ khi có ít nhất hai mẫu tốc độ thật.

**Hủy tải** giữ dữ liệu đã xác minh trong `<output>.part` và checkpoint
`<output>.part.state.json`; chưa tạo file đầu ra khi chưa xác minh SHA-256 toàn tệp.
Mở lại ứng dụng sẽ lấy metadata mới, đối chiếu checkpoint và hash lại từng chunk trên đĩa trước khi hiện
**Tiếp tục tải**. Chunk sai được tải lại; chunk đúng không cần yêu cầu qua mạng.
Nếu metadata, kích thước chunk hoặc dữ liệu tạm không khớp, ứng dụng giữ nguyên dữ liệu cũ;
chỉ **Tải lại từ đầu** sau xác nhận mới thay thế dữ liệu `.part`.
Nếu file đích đã tồn tại, giao diện hỏi trước khi ghi đè. CLI mặc định tải mới;
dùng `--resume` nếu muốn tiếp tục phiên hỗ trợ checkpoint.


# Chạy trên một máy

## 1. Chuẩn bị file

Tạo thư mục `data` và đặt file vào đó:

```text
data/config.dat
```

Ba server localhost có thể cùng đọc file này.

## 2. Chạy ba server

Mở ba terminal trong thư mục dự án.

### Server S1

```bash
python server.py --host 127.0.0.1 --port 5001 --file data/config.dat
```

### Server S2

```bash
python server.py --host 127.0.0.1 --port 5002 --file data/config.dat
```

### Server S3

```bash
python server.py --host 127.0.0.1 --port 5003 --file data/config.dat
```

Kết quả trên mỗi server có dạng:

```text
Serving config.dat on 127.0.0.1:5001
```

## 3. Tạo cấu hình client

Trên Windows PowerShell:

```powershell
Copy-Item client_config.example.json client_config.json
```

Trên Linux:

```bash
cp client_config.example.json client_config.json
```

Cấu hình localhost:

```json
{
  "servers": [
    {"name": "S1", "host": "127.0.0.1", "port": 5001},
    {"name": "S2", "host": "127.0.0.1", "port": 5002},
    {"name": "S3", "host": "127.0.0.1", "port": 5003}
  ],
  "filename": "config.dat",
  "output": "downloads/config.dat",
  "chunk_size": 262144,
  "connect_timeout": 5,
  "read_timeout": 60,
  "reconnect_attempts": 3
}
```

Các thuộc tính:

| Thuộc tính | Ý nghĩa |
|---|---|
| `servers` | Danh sách tên, IP và port của các server |
| `filename` | Tên file cần tải; không phải đường dẫn |
| `output` | Đường dẫn file đầu ra, tính tương đối từ vị trí file cấu hình |
| `chunk_size` | Kích thước chunk, từ 1 byte đến 1 MiB |
| `connect_timeout` | Số giây chờ thiết lập kết nối |
| `read_timeout` | Số giây tối đa chờ dữ liệu trên socket |
| `reconnect_attempts` | Số lần kết nối lại khi server mất kết nối |

## 4. Chạy client

Chạy chế độ trực quan (Terminal Live Visual Dashboard):

```bash
python client.py --config client_config.json --visual
```

Chạy chế độ dòng lệnh cơ bản:

```bash
python client.py --config client_config.json
```

Tiếp tục tải dở dang từ checkpoint:

```bash
python client.py --config client_config.json --visual --resume
```

Kết quả mẫu:

```text
Connecting:
  S1 127.0.0.1:5001
  S2 127.0.0.1:5002
  S3 127.0.0.1:5003
Progress: 40/40 (100.0%)
File size: 10.00 MiB
  S1: 14 chunks, 3670016 bytes, 5200.0 Kbps
  S2: 13 chunks, 3407872 bytes, 4800.0 Kbps
  S3: 13 chunks, 3407872 bytes, 4700.0 Kbps
SHA-256 verified: aecf...
Saved: .../downloads/config.dat
```

# Chạy trên VMware hoặc nhiều máy thật

Ví dụ mô hình mạng:

| Máy | IP | Port |
|---|---|---|
| S1 | `192.168.10.11` | `5000` |
| S2 | `192.168.10.12` | `5000` |
| S3 | `192.168.10.13` | `5000` |
| C1 | `192.168.10.20` | — |

## 1. Cấu hình mạng

Các máy phải nằm trong cùng mạng và liên lạc được với nhau. Với VMware có thể dùng:

- **Host-only** để demo nội bộ trên máy cá nhân.
- **Bridged** để VM xuất hiện như một máy riêng trong LAN.
- **NAT** nếu đã cấu hình để các VM kết nối trực tiếp được với nhau.

Từ C1, kiểm tra:

```bash
ping 192.168.10.11
ping 192.168.10.12
ping 192.168.10.13
```

## 2. Chạy server

Trên mỗi S1, S2, S3:

1. Clone repository.
2. Đặt cùng nội dung `config.dat` vào `data/config.dat`.
3. Chạy server trên mọi network interface.

```bash
python server.py --host 0.0.0.0 --port 5000 --file data/config.dat
```

`0.0.0.0` chỉ dùng ở phía server. Client phải sử dụng IP thật của từng server.

Nếu thay đổi `config.dat` khi server đang chạy, phải khởi động lại server để tính lại metadata và SHA-256.

## 3. Mở firewall

Windows PowerShell với quyền Administrator:

```powershell
New-NetFirewallRule `
  -DisplayName "Share Download TCP 5000" `
  -Direction Inbound `
  -Protocol TCP `
  -LocalPort 5000 `
  -Action Allow
```

Linux dùng UFW:

```bash
sudo ufw allow 5000/tcp
```

## 4. Cấu hình client C1

```json
{
  "servers": [
    {"name": "S1", "host": "192.168.10.11", "port": 5000},
    {"name": "S2", "host": "192.168.10.12", "port": 5000},
    {"name": "S3", "host": "192.168.10.13", "port": 5000}
  ],
  "filename": "config.dat",
  "output": "downloads/config.dat",
  "chunk_size": 262144,
  "connect_timeout": 5,
  "read_timeout": 60,
  "reconnect_attempts": 3
}
```

Chạy:

```bash
python client.py --config client_config.json
```

# Quy tắc chọn server

- Ba server có cùng metadata và hash: dùng cả ba.
- Hai server giống nhau, một server khác: dùng hai server giống nhau và cảnh báo server bị loại.
- Hai server phản hồi nhưng hash khác nhau: dừng vì không có căn cứ chọn bản đúng.
- Một server hợp lệ: vẫn tải được nhưng không còn tải đa nguồn.
- Không server hợp lệ: báo lỗi và không tạo file đích.

# Kiểm tra SHA-256 thủ công

Windows:

```powershell
Get-FileHash data/config.dat -Algorithm SHA256
Get-FileHash downloads/config.dat -Algorithm SHA256
```

Linux:

```bash
sha256sum data/config.dat
sha256sum downloads/config.dat
```

Hash nguồn và file tải về phải giống nhau.

# Thử khả năng chịu lỗi

1. Khởi động ba server và client.
2. Trong lúc client tải, dừng một server bằng `Ctrl+C`.
3. Hai server còn lại tiếp tục xử lý các chunk chưa hoàn thành.
4. Client chỉ xuất bản file khi SHA-256 toàn file hợp lệ.

Với file 10 MiB trên localhost, quá trình có thể kết thúc rất nhanh. Khi demo có thể dùng file lớn hơn hoặc giới hạn băng thông VM để dễ quan sát.

# Công cụ mô phỏng mạng và Demo trực quan

Hệ thống cung cấp công cụ giả lập router phân phối lưu lượng (`tools/simulate.py`) để quan sát phản ứng của client dưới các điều kiện mạng thực tế (nghẽn mạng, bóp băng thông, rớt gói tin, server sập giữa chừng):

```bash
# Chạy demo cân bằng tải và băng thông bất đối xứng:
python tools/simulate.py

# Giả lập rớt gói 5% trên máy chủ S2:
python tools/simulate.py --loss 0.05

# Giả lập máy chủ S3 bị sập đột ngột ở 35% tiến độ (Failover):
python tools/simulate.py --failover
```

# Chạy kiểm thử

Chạy bộ kiểm thử tự động toàn diện bằng `pytest` hoặc `unittest`:

```bash
# Chạy toàn bộ 48+ test cases Unit/Integration:
python -m pytest

# Chạy bằng unittest chuẩn:
python -m unittest discover -s tests -v

# Chạy ma trận 6 kịch bản kiểm thử E2E thực nghiệm:
python tests/e2e/test_matrix.py
```

# Tài liệu kỹ thuật chi tiết

- **Đặc tả giao thức truyền thông RFC-style**: Xem [`docs/PROTOCOL.md`](docs/PROTOCOL.md)
- **Kế hoạch kiểm thử và nghiệm thu**: Xem [`docs/test_plan.md`](docs/test_plan.md)
- **Cẩm nang bảo vệ đồ án & câu hỏi vấn đáp**: Xem [`docs/defense_guide.md`](docs/defense_guide.md)

Xem trợ giúp CLI:

```bash
python server.py --help
python client.py --help
python tools/simulate.py --help
```

# Xử lý lỗi

## `Connection refused`

Kiểm tra:

- Server đã chạy chưa.
- IP và port trong cấu hình có đúng không.
- Firewall có cho phép TCP port không.
- Khi chạy nhiều máy, server có bind `0.0.0.0` không.

## `no valid metadata responses`

Client không nhận được metadata hợp lệ từ server nào. Kiểm tra kết nối, tên file và firewall.

## `no metadata majority`

Các server đang chứa nhiều phiên bản `config.dat` khác nhau. Sao chép lại cùng một file và khởi động lại server.

## `all usable servers failed before download completed`

Mọi server hợp lệ đã mất kết nối hoặc hết số lần kết nối lại.

## Còn file `.part`

Phiên tải chưa hoàn tất hoặc SHA-256 toàn file không hợp lệ. File `.part` không phải file kết quả hoàn chỉnh.

# Quy trình Git đề xuất

Cập nhật nhánh chính:

```bash
git switch main
git pull origin main
```

Tạo nhánh cho thay đổi mới:

```bash
git switch -c feature/ten-tinh-nang
```

Commit và push:

```bash
git add .
git commit -m "feat: mô tả thay đổi"
git push -u origin feature/ten-tinh-nang
```

Sau đó tạo Pull Request trên GitHub và merge vào `main` sau khi kiểm tra.