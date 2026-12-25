/* Some plugins pass "1.1" as a WinHTTP version. Wine sends it verbatim.
 * Adapt only the affected plugin's import, for the lifetime of this process. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winhttp.h>
#include "WinHttpRequest.h"

static BOOL install(HMODULE plugin) {
    BYTE *base=(BYTE *)plugin;
    const IMAGE_DOS_HEADER *dos=(const IMAGE_DOS_HEADER *)base;
    const IMAGE_NT_HEADERS *nt=(const IMAGE_NT_HEADERS *)(base + dos->e_lfanew);
    const IMAGE_OPTIONAL_HEADER *header=&nt->OptionalHeader;
    if(header->NumberOfRvaAndSizes<=IMAGE_DIRECTORY_ENTRY_IAT)return FALSE;
    IMAGE_DATA_DIRECTORY iat=header->DataDirectory[IMAGE_DIRECTORY_ENTRY_IAT];
    if(!iat.VirtualAddress || iat.VirtualAddress>=header->SizeOfImage ||
        iat.Size>header->SizeOfImage - iat.VirtualAddress || iat.VirtualAddress % sizeof(void *))
        return FALSE;

    /* Match the resolved function, leaving any other bridge's replacement intact. */
    void **slots=(void **)(base + iat.VirtualAddress);
    for(DWORD i=0; i<iat.Size / sizeof(void *); ++i) {
        if(slots[i]==open_request)return TRUE;
        if(slots[i]!=WinHttpOpenRequest)continue;
        HMODULE self;
        if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                               (LPCWSTR)open_request,&self))return FALSE;
        DWORD old,ignored;
        if(!VirtualProtect(slots + i,sizeof(void *),PAGE_READWRITE,&old))return FALSE;
        void *previous=InterlockedCompareExchangePointer(slots + i,open_request,WinHttpOpenRequest);
        BOOL restored=VirtualProtect(slots + i,sizeof(void *),old,&ignored);
        return restored && (previous==WinHttpOpenRequest || previous==open_request);
    }
    return FALSE;
}

__declspec(dllexport) BOOL WINAPI InstallHttpCompatibility(void) {
    /* Load before the first self-test even if Unity has not yet resolved its
     * native imports. Keep this reference alive so the import stays adapted. */
    static const WCHAR path[]=L"C:\\AirmaiDX\\Package\\Sinmai_Data\\Plugins\\chimelib_dll.dll";
    HMODULE plugin=LoadLibraryW(path);
    if(!plugin)return FALSE;
    if(install(plugin))return TRUE;
    FreeLibrary(plugin);
    return FALSE;
}

BOOL WINAPI DllMain(HINSTANCE instance,DWORD reason,LPVOID reserved) {
    (void)instance; (void)reason; (void)reserved;
    return TRUE;
}
