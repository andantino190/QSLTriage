# eQSL.cc Service Protocol

> 出典: QLog（GPL）のソースコードを読んで、書式や手順を文章でまとめたもの。ソースコードそのものは含まない。
>
> 位置づけ: QLogのソースコードを読んでeQSL.ccとの通信を調べた参考資料。`fetch`の現在の仕様と将来の`apply`の方針は[SPEC.md](../../SPEC.md)を正とする。

## Scope

QLog communicates with eQSL.cc in `service/eqsl/Eqsl.cpp` and
`service/eqsl/Eqsl.h`. The implementation uses HTTPS browser-facing pages
rather than a structured, versioned JSON or XML API.

QLog uses one `QNetworkAccessManager` for each service object. Responses are
dispatched through the manager's `finished` signal and handled in
`EQSLUploader::processReply()` or `EQSLQSLDownloader::processReply()`.

## Credentials

The eQSL username is stored by `LogParam::getEQSLLogbookUsername()`. The
password is retrieved through the credential store under the `eQSL` key.

Credentials are accepted by the eQSL pages in request parameters or form
fields; QLog does not authenticate using OAuth or a server-issued session
token.

## Uploading QSOs

### Request

- Method: `POST`
- URL: `https://www.eQSL.cc/qslcard/ImportADIF.cfm`
- Content type: `multipart/form-data`

The multipart request contains:

| Field | Content |
| --- | --- |
| `eqsl_user` | eQSL username |
| `eqsl_pswd` | eQSL password |
| `Filename` | ADIF file, with `application/octet-stream` content |

QLog generates the ADIF body locally and uploads it as the `Filename` field.
The generated ADIF can include these fields:

- `start_time`
- `callsign`
- `mode`
- `freq`
- `band`
- `prop_mode`
- `rst_sent`
- `submode`
- `sat_mode`
- `sat_name`
- `my_cnty`
- `my_gridsquare`
- `qslmsg`
- `comment`

For an explicitly selected QTH profile, QLog adds
`app_eqsl_qth_nickname=<profile name>` to the ADIF application tags.

The `qslmsg` field is omitted when the upload options disable QSL messages.
It is replaced with the QSO comment when the comment-as-QSL-message option is
enabled. The `comment` field is removed after this transformation.

### Upload response

The HTTP status must be in the 2xx range and `QNetworkReply::NoError` must be
reported.

QLog reads the response body as text and recognizes these prefixes:

| Response prefix | QLog result |
| --- | --- |
| `Result: (.*)` | Upload succeeded |
| `Error: (.*)` | Upload failed with the captured text |
| `Warning: (.*)` | Upload succeeded |
| `Caution: (.*)` | Upload failed with the captured text |
| No recognized prefix | Unknown response error |

## Downloading In-Box QSOs

Downloading an ADIF is a two-stage GET process.

### Stage 1: Locate the ADIF filename

- Method: `GET`
- URL: `https://www.eQSL.cc/qslcard/DownloadInBox.cfm`

Supported query parameters:

| Parameter | Meaning |
| --- | --- |
| `UserName` | eQSL username |
| `Password` | eQSL password |
| `QTHNickname` | Optional QTH profile nickname |
| `LimitDateLo` | Lower QSO date limit |
| `LimitDateHi` | Upper QSO date limit |
| `RcvdSince` | Return records received since this date |

For a date-range download, QLog uses `MM/dd/yyyy` values in `LimitDateLo`
and `LimitDateHi`. For a received-since download, it uses `yyyyMMdd` in
`RcvdSince`.

QLog treats these response texts as authentication or callsign errors:

- `No such Username/Password found`
- `No such Callsign found`

The response HTML is parsed with the regular expression
`/downloadedfiles/(.*.adi)">.ADI file`. The captured filename identifies the
ADIF available for stage 2.

The text `You have no log entries` means that no records are available and
returns a successful empty result.

If neither case is recognized, QLog reports that the ADIF filename was not
found.

### Stage 2: Download the ADIF

- Method: `GET`
- URL: `https://www.eQSL.cc/downloadedfiles/<filename>`

The response body must contain an ADIF `<EOH>` header and must end in `<EOH>`
or `<EOR>`. The result is checked against both conditions before import.

QLog stores the response in a temporary file, because the Qt network stream
position is not used reliably with `QTextStream` in this path. It then imports
the ADIF through `AdiFormat::runQSLImport()` with the eQSL source type.

The download has progress reporting and cancellation support. Cancellation
aborts the active `QNetworkReply`.

## Downloading a QSL Card Image

Image retrieval is also a two-stage GET process.

### Stage 1: Locate the image URL

- Method: `GET`
- URL: `https://www.eQSL.cc/qslcard/GeteQSL.cfm`

Query parameters:

| Parameter | Meaning |
| --- | --- |
| `UserName` | eQSL username |
| `Password` | eQSL password |
| `CallsignFrom` | QSO callsign |
| `QSOYear` | UTC year |
| `QSOMonth` | UTC month |
| `QSODay` | UTC day |
| `QSOHour` | UTC hour |
| `QSOMinute` | UTC minute |
| `QSOBand` | QSO band |
| `QSOMode` | QSO mode |

The response is scanned for an HTML image tag matching
`<img src="(.*)" alt`. The captured value is treated as a relative eQSL
image URL.

Known error text is parsed from:

- `No such Username/Password found`
- `Error: (.*)`
- `Warning: (.*) --`

### Stage 2: Download the image

- Method: `GET`
- URL: `https://www.eQSL.cc<captured-relative-url>`

The response bytes are written to a temporary cache file and stored as raw
bytes in `QSLStorage` under the eQSL QSL type. A matching cached image is reused
before a network request is made.

The cache filename is:

```text
YYYYMMDD_<QSO ID>_<callsign>_eqsl.jpg
```

Characters outside the cache filename's expected callsign format are replaced
with underscores.

## HTTP and Reply Handling

Both upload and download classes require a successful HTTP status and no
`QNetworkReply` error. The accepted status range is 200 through 299.

A transport or HTTP failure emits the service's existing error signal. An
operation cancellation is reported as a download cancellation where applicable.

For one service object, only one `currentReply` is considered active at a
time. A new request warns if a previous reply is still in progress. Starting
another request should therefore be avoided until the active reply completes
or is aborted.

The implementation does not set a custom `User-Agent` header for eQSL
requests.

## Protocol Characteristics

- Transport: HTTPS
- Upload encoding: `multipart/form-data`
- Download encoding: URL query parameters
- Authentication: Credentials embedded in form fields or query parameters
- Response types: HTML, plain response text, ADIF, or image bytes
- API style: Browser-facing page workflow, with regular-expression HTML/text
  parsing
- Retry policy: No application-level eQSL retry loop is implemented

This protocol should be treated as page-based integration rather than a stable
API contract. Changes to eQSL page URLs, field names, HTML structure, or
response prefixes require corresponding updates to `Eqsl.cpp`.

AI-Agent: GitHub Copilot
