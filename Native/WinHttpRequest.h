static HINTERNET WINAPI open_request(HINTERNET connection,LPCWSTR verb,LPCWSTR path,
                                    LPCWSTR version,LPCWSTR referrer,LPCWSTR *accept,DWORD flags) {
    if(version&&version[0]==L'1'&&version[1]==L'.'&&version[2]==L'1'&&!version[3])
        version=L"HTTP/1.1";
    return WinHttpOpenRequest(connection,verb,path,version,referrer,accept,flags);
}
