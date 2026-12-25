/* Build once as the fixture plugin, once as its caller. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winhttp.h>
#ifdef FIXTURE
__declspec(dllexport) HINTERNET WINAPI OpenRequest(HINTERNET connection,LPCWSTR verb,LPCWSTR path,
                                                 LPCWSTR version,LPCWSTR referrer,LPCWSTR *accept,DWORD flags) {
    return WinHttpOpenRequest(connection,verb,path,version,referrer,accept,flags);
}
#else
#include <stdio.h>
#include <stdlib.h>

typedef BOOL (WINAPI *Install)(void);
typedef HINTERNET (WINAPI *Open)(HINTERNET,LPCWSTR,LPCWSTR,LPCWSTR,LPCWSTR,LPCWSTR *,DWORD);
#define CHECK(expr) do { if(!(expr)) { fprintf(stderr,"%s failed (%lu)\n",#expr,GetLastError()); return 1; } } while(0)

static int send_request(HINTERNET connection,Open open_request,LPCWSTR version) {
    LPCWSTR accept[]={L"application/json",NULL};
    HINTERNET request=open_request(connection,L"POST",L"/qrcode/api/alive_check",version,
                                    L"http://localhost/",accept,0);
    CHECK(request);
    CHECK(WinHttpSendRequest(request,NULL,0,(void *)"{}",2,2,0));
    CHECK(WinHttpReceiveResponse(request,NULL));
    DWORD status,size=sizeof(status);
    CHECK(WinHttpQueryHeaders(request,WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                              NULL,&status,&size,NULL) && status==204);
    CHECK(WinHttpCloseHandle(request));
    return 0;
}

int main(int argc,char **argv) {
    CHECK(argc==2);
    HMODULE bridge=LoadLibraryW(L"C:\\AirmaiWinHttp.dll");
    CHECK(bridge);
    Install install=(Install)(void *)GetProcAddress(bridge,"InstallHttpCompatibility");
    CHECK(install && install());
    CHECK(FreeLibrary(bridge));
    HMODULE plugin=GetModuleHandleW(L"chimelib_dll.dll");
    CHECK(plugin);
    Open adapted=(Open)(void *)GetProcAddress(plugin,"OpenRequest");
    CHECK(adapted);
    HINTERNET session=WinHttpOpen(L"AirmaiDX test",WINHTTP_ACCESS_TYPE_NO_PROXY,NULL,NULL,0);
    CHECK(session);
    HINTERNET connection=WinHttpConnect(session,L"127.0.0.1",(INTERNET_PORT)atoi(argv[1]),0);
    CHECK(connection);
    /* The caller's own import remains unaffected. */
    CHECK(!send_request(connection,WinHttpOpenRequest,L"1.1"));
    CHECK(!send_request(connection,adapted,L"1.1"));
    CHECK(!send_request(connection,adapted,NULL));
    CHECK(!send_request(connection,adapted,L"HTTP/1.1"));
    CHECK(!send_request(connection,adapted,L"HTTP/1.0"));
    CHECK(!send_request(connection,adapted,L"1.10"));
    CHECK(WinHttpCloseHandle(connection));
    CHECK(WinHttpCloseHandle(session));
    return 0;
}
#endif
