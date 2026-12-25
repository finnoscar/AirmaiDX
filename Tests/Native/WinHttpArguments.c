/* Exercise the exact wrapper on the host without Wine or a TLS connection. */
#include <assert.h>
#include <stdint.h>
#include <wchar.h>

#define WINAPI
#define WINHTTP_FLAG_SECURE 0x00800000
typedef void *HINTERNET;
typedef const wchar_t *LPCWSTR;
typedef uint32_t DWORD;

static int session,result;
static LPCWSTR method=L"POST",object=L"/path",source=L"https://localhost/";
static LPCWSTR types[]={L"application/json",NULL};
static DWORD expected_flags;
static LPCWSTR expected_version;

static HINTERNET WinHttpOpenRequest(HINTERNET connection,LPCWSTR verb,LPCWSTR path,LPCWSTR version,
                                    LPCWSTR referrer,LPCWSTR *accept,DWORD flags) {
    assert(connection==&session && verb==method && path==object);
    assert(referrer==source && accept==types && flags==expected_flags);
    if(expected_version && !wcscmp(expected_version,L"1.1"))
        assert(version && !wcscmp(version,L"HTTP/1.1"));
    else
        assert(version==expected_version);
    return &result;
}

#include "../../Native/WinHttpRequest.h"

int main(void) {
    LPCWSTR versions[]={NULL,L"",L"1",L"1.",L"1.1",L"1.10",L" 1.1",L"1.1 ",L"HTTP/1.0",L"HTTP/1.1"};
    DWORD flags[]={0,WINHTTP_FLAG_SECURE,WINHTTP_FLAG_SECURE | 0x100};
    for(size_t i=0; i<sizeof(versions) / sizeof(*versions); ++i) {
        for(size_t j=0; j<sizeof(flags) / sizeof(*flags); ++j) {
            expected_version=versions[i];
            expected_flags=flags[j];
            assert(open_request(&session,method,object,versions[i],source,types,flags[j])==&result);
        }
    }
}
