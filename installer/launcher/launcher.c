/* Steady.exe - the app's own executable.
 *
 * It lives next to python312.dll in the private runtime folder and runs Python *inside its own process*, so the
 * window Windows sees belongs to Steady.exe: pinning it to the taskbar pins Steady (not pythonw.exe), the taskbar
 * and Alt+Tab show Steady's icon, and a click on the pinned icon opens Steady.
 *
 *   Steady.exe                 -> runs ..\app\run.py, with an instant splash while Python and Qt load
 *   Steady.exe <python args>   -> behaves exactly like pythonw.exe (Setup's checks, restarts, tools)
 *
 * The splash closes when Steady's window appears (the app posts WM_CLOSE to the "SteadySplash" window) or after
 * 60 seconds. Built with:  python -m ziglang cc -target x86_64-windows-gnu -O2 -mwindows launcher.c launcher.rc -o Steady.exe
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
#include <shellapi.h>

typedef int (*PyMainFn)(int, wchar_t **);

static const char *GLYPHS[6][7] = {
    {".####", "#....", "#....", ".###.", "....#", "....#", "####."},   /* S */
    {"#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."},   /* T */
    {"#####", "#....", "#....", "####.", "#....", "#....", "#####"},   /* E */
    {".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"},   /* A */
    {"####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."},   /* D */
    {"#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."},   /* Y */
};

#define SW 520
#define SH 300
static int g_tick = 0;

static void dot(HDC dc, int x, int y, int r, COLORREF c) {
    HBRUSH b = CreateSolidBrush(c);
    HGDIOBJ ob = SelectObject(dc, b);
    HGDIOBJ op = SelectObject(dc, GetStockObject(NULL_PEN));
    Ellipse(dc, x - r, y - r, x + r + 1, y + r + 1);
    SelectObject(dc, op);
    SelectObject(dc, ob);
    DeleteObject(b);
}

static void paint(HWND h) {
    PAINTSTRUCT ps;
    HDC wdc = BeginPaint(h, &ps);
    HDC dc = CreateCompatibleDC(wdc);
    HBITMAP bm = CreateCompatibleBitmap(wdc, SW, SH);
    HGDIOBJ old = SelectObject(dc, bm);
    RECT r = {0, 0, SW, SH};
    HBRUSH bg = CreateSolidBrush(RGB(7, 8, 10));
    FillRect(dc, &r, bg);
    DeleteObject(bg);
    /* faint LED field */
    for (int y = 10; y < SH; y += 14)
        for (int x = 10; x < SW; x += 14) dot(dc, x, y, 1, RGB(22, 26, 30));
    /* STEADY in the dot font */
    int pitch = 13, rad = 4;
    int total = 6 * 6 * pitch - pitch;
    int x0 = (SW - total) / 2 + rad, y0 = 92;
    for (int g = 0; g < 6; g++)
        for (int gy = 0; gy < 7; gy++)
            for (int gx = 0; gx < 5; gx++)
                if (GLYPHS[g][gy][gx] == '#') dot(dc, x0 + (g * 6 + gx) * pitch, y0 + gy * pitch, rad, RGB(236, 240, 238));
    /* the loading chase: 12 dots, the lit one runs left to right */
    int n = 12, lx = (SW - (n - 1) * 16) / 2;
    for (int i = 0; i < n; i++) {
        int d = (g_tick - i) % n;
        if (d < 0) d += n;
        COLORREF c = d == 0 ? RGB(61, 240, 122) : d == 1 ? RGB(40, 150, 80) : d == 2 ? RGB(28, 90, 52) : RGB(28, 33, 38);
        dot(dc, lx + i * 16, 222, 3, c);
    }
    /* thin frame */
    HPEN pen = CreatePen(PS_SOLID, 1, RGB(30, 36, 42));
    HGDIOBJ op = SelectObject(dc, pen);
    HGDIOBJ ob = SelectObject(dc, GetStockObject(NULL_BRUSH));
    RoundRect(dc, 0, 0, SW, SH, 14, 14);
    SelectObject(dc, op);
    SelectObject(dc, ob);
    DeleteObject(pen);
    BitBlt(wdc, 0, 0, SW, SH, dc, 0, 0, SRCCOPY);
    SelectObject(dc, old);
    DeleteObject(bm);
    DeleteDC(dc);
    EndPaint(h, &ps);
}

static LRESULT CALLBACK splash_proc(HWND h, UINT m, WPARAM w, LPARAM l) {
    switch (m) {
    case WM_TIMER:
        if (w == 1) { g_tick++; InvalidateRect(h, NULL, FALSE); }
        if (w == 2) DestroyWindow(h);
        return 0;
    case WM_PAINT: paint(h); return 0;
    case WM_ERASEBKGND: return 1;
    case WM_CLOSE: DestroyWindow(h); return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

static DWORD WINAPI splash_thread(LPVOID unused) {
    (void)unused;
    HINSTANCE inst = GetModuleHandleW(NULL);
    WNDCLASSEXW wc = {0};
    wc.cbSize = sizeof(wc);
    wc.style = CS_DROPSHADOW;
    wc.lpfnWndProc = splash_proc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursor(NULL, IDC_APPSTARTING);
    wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    wc.lpszClassName = L"SteadySplash";
    RegisterClassExW(&wc);
    RECT wa;
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &wa, 0);
    int x = wa.left + ((wa.right - wa.left) - SW) / 2, y = wa.top + ((wa.bottom - wa.top) - SH) / 2;
    HWND h = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_TOPMOST, L"SteadySplash", L"Steady", WS_POPUP, x, y, SW, SH,
                             NULL, NULL, inst, NULL);
    if (!h) return 0;
    SetWindowRgn(h, CreateRoundRectRgn(0, 0, SW + 1, SH + 1, 14, 14), TRUE);
    ShowWindow(h, SW_SHOWNOACTIVATE);
    UpdateWindow(h);
    SetTimer(h, 1, 70, NULL);
    SetTimer(h, 2, 60000, NULL);
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return 0;
}

static void fail(const wchar_t *what) {
    wchar_t buf[1024];
    swprintf(buf, 1024, L"Steady could not start: %ls\n\nRun Setup again to repair it.", what);
    MessageBoxW(NULL, buf, L"Steady", MB_OK | MB_ICONERROR);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show) {
    (void)inst; (void)prev; (void)cmd; (void)show;
    wchar_t exe[MAX_PATH], dir[MAX_PATH], dll[MAX_PATH], script[MAX_PATH];
    GetModuleFileNameW(NULL, exe, MAX_PATH);
    SetEnvironmentVariableW(L"STEADY_LAUNCHER", exe);      /* lets an in-app update restart Steady through Steady.exe */
    wcscpy(dir, exe);
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    swprintf(dll, MAX_PATH, L"%ls\\python312.dll", dir);
    swprintf(script, MAX_PATH, L"%ls\\..\\app\\run.py", dir);

    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    /* opened by the user (no arguments, or a file to open): run Steady with a splash. Python-style arguments
       (-c, -m, a .py script) mean Setup, a restart or a tool is using Steady.exe as its Python. */
    int plain = (argc <= 1);
    if (argc > 1 && argv[1][0] != L'-') {
        size_t n = wcslen(argv[1]);
        int py_script = n > 3 && (_wcsicmp(argv[1] + n - 3, L".py") == 0 || (n > 4 && _wcsicmp(argv[1] + n - 4, L".pyw") == 0));
        if (!py_script) plain = 1;
    }
    if (plain) CreateThread(NULL, 0, splash_thread, NULL, 0, NULL);

    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) { fail(L"python312.dll is missing"); return 1; }
    PyMainFn py_main = (PyMainFn)GetProcAddress(py, "Py_Main");
    if (!py_main) { fail(L"Py_Main not found"); return 1; }

    if (plain) {
        wchar_t full[MAX_PATH];
        GetFullPathNameW(script, MAX_PATH, full, NULL);
        wchar_t **args = (wchar_t **)LocalAlloc(LPTR, sizeof(wchar_t *) * (argc + 2));
        args[0] = exe;
        args[1] = full;
        for (int i = 1; i < argc; i++) args[i + 1] = argv[i];      /* e.g. a video double-clicked in Explorer */
        return py_main(argc + 1, args);
    }
    return py_main(argc, argv);
}
