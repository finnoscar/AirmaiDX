// Run in an isolated Wine prefix. No certificates are added to any trust store.
#include <windows.h>
#include <wincrypt.h>
#include <winhttp.h>
#include <stdio.h>
#include <stdlib.h>

static int check_policy(DWORD errors,DWORD flags,DWORD expected) {
    CERT_CHAIN_ELEMENT leaf={0};
    CERT_SIMPLE_CHAIN chain={0};
    CERT_CHAIN_CONTEXT context={0};
    CERT_CHAIN_POLICY_PARA policy={0};
    CERT_CHAIN_POLICY_STATUS status={0};
    PCERT_CHAIN_ELEMENT elements[]={ &leaf };
    PCERT_SIMPLE_CHAIN chains[]={ &chain };
    leaf.cbSize=sizeof(leaf);
    chain.cbSize=sizeof(chain);
    chain.cElement=1;
    chain.rgpElement=elements;
    context.cbSize=sizeof(context);
    context.cChain=1;
    context.rgpChain=chains;
    leaf.TrustStatus.dwErrorStatus=chain.TrustStatus.dwErrorStatus=context.TrustStatus.dwErrorStatus=errors;
    policy.cbSize=sizeof(policy);
    policy.dwFlags=flags;
    status.cbSize=sizeof(status);
    if(!CertVerifyCertificateChainPolicy(CERT_CHAIN_POLICY_SSL,&context,&policy,&status))
        return 1;
    printf("errors=%08lx flags=%08lx policy=%08lx expected=%08lx\n",
           errors,flags,status.dwError,expected);
    return status.dwError!=expected;
}

static int reject_self_signed(INTERNET_PORT port) {
    HINTERNET session=WinHttpOpen(L"RuntimeTest",WINHTTP_ACCESS_TYPE_NO_PROXY,
                                    WINHTTP_NO_PROXY_NAME,WINHTTP_NO_PROXY_BYPASS,0);
    HINTERNET server=WinHttpConnect(session,L"localhost",port,0);
    HINTERNET request=WinHttpOpenRequest(server,L"GET",L"/",NULL,
                                          WINHTTP_NO_REFERER,WINHTTP_DEFAULT_ACCEPT_TYPES,
                                          WINHTTP_FLAG_SECURE);
    if(!request)return 1;
    BOOL sent=WinHttpSendRequest(request,WINHTTP_NO_ADDITIONAL_HEADERS,0,
                                   WINHTTP_NO_REQUEST_DATA,0,0,0);
    DWORD error=sent ? 0 : GetLastError();
    printf("untrusted_https=%lu\n",error);
    WinHttpCloseHandle(request);
    WinHttpCloseHandle(server);
    WinHttpCloseHandle(session);
    // Wine 10 maps the certificate error to a generic channel failure.
    // The runner also checks WinHTTP’s underlying INVALID_CA trace.
    return error!=ERROR_WINHTTP_SECURE_INVALID_CA && error!=ERROR_WINHTTP_SECURE_FAILURE &&
           error!=ERROR_WINHTTP_SECURE_CHANNEL_ERROR;
}

int main(int argc,char **argv) {
    HMODULE module=GetModuleHandleW(L"crypt32.dll");
    if(!module)return 2;
    const IMAGE_DOS_HEADER *dos=(const IMAGE_DOS_HEADER *)module;
    const IMAGE_NT_HEADERS *pe=(const IMAGE_NT_HEADERS *)((BYTE *)module + dos->e_lfanew);
    printf("crypt32_stamp=%08lx size=%08lx\n",pe->FileHeader.TimeDateStamp,pe->OptionalHeader.SizeOfImage);
    DWORD unknown=CERT_TRUST_IS_OFFLINE_REVOCATION | CERT_TRUST_REVOCATION_STATUS_UNKNOWN;
    DWORD flags=CERT_CHAIN_POLICY_IGNORE_ALL_REV_UNKNOWN_FLAGS;
    int failures=check_policy(0,0,0);
    failures+=check_policy(CERT_TRUST_IS_OFFLINE_REVOCATION,flags,0);
    failures+=check_policy(unknown,flags,0);
    failures+=check_policy(unknown,0,CRYPT_E_REVOCATION_OFFLINE);
    failures+=check_policy(CERT_TRUST_IS_REVOKED,flags,CRYPT_E_REVOKED);
    failures+=check_policy(CERT_TRUST_IS_UNTRUSTED_ROOT,flags,CERT_E_UNTRUSTEDROOT);
    failures+=check_policy(CERT_TRUST_IS_NOT_TIME_VALID,flags,CERT_E_EXPIRED);
    failures+=check_policy(CERT_TRUST_IS_NOT_SIGNATURE_VALID,flags,TRUST_E_CERT_SIGNATURE);
    if(argc==2) failures+=reject_self_signed((INTERNET_PORT)atoi(argv[1]));
    return failures!=0;
}
