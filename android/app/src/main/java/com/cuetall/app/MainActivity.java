package com.cuetall.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.util.Locale;

public class MainActivity extends Activity {
    private static final String PREFS = "cuetall_prefs";
    private static final String KEY_SERVER = "server_url";
    private static final int MENU_REFRESH = 1;
    private static final int MENU_CHANGE_SERVER = 2;
    private static final int REQUEST_FILE_CHOOSER = 1001;

    private WebView webView;
    private EditText serverInput;
    private String serverUrl = "";
    private boolean showingSetup = true;
    private ValueCallback<Uri[]> filePathCallback;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setTitle("CueTall");
        CookieManager.getInstance().setAcceptCookie(true);
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        serverUrl = normalizeServerUrl(prefs.getString(KEY_SERVER, ""));
        if (serverUrl.isEmpty()) {
            showSetupView();
        } else {
            showWebView(serverUrl);
        }
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void showSetupView() {
        showingSetup = true;
        if (webView != null && webView.getParent() instanceof ViewGroup) {
            ((ViewGroup) webView.getParent()).removeView(webView);
        }

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER_HORIZONTAL);
        root.setPadding(dp(24), dp(48), dp(24), dp(24));
        root.setBackgroundColor(Color.parseColor("#F5F5F7"));

        TextView title = new TextView(this);
        title.setText("CueTall");
        title.setTextSize(30);
        title.setTextColor(Color.parseColor("#16161A"));
        title.setGravity(Gravity.CENTER);
        root.addView(title);

        TextView description = new TextView(this);
        description.setText("连接你的 CueTall 服务\n请确保手机与运行 CueTall 的设备在同一局域网");
        description.setTextSize(15);
        description.setTextColor(Color.parseColor("#515154"));
        description.setGravity(Gravity.CENTER);
        description.setPadding(0, dp(12), 0, dp(24));
        root.addView(description);

        serverInput = new EditText(this);
        serverInput.setHint("http://192.168.1.10:8766");
        serverInput.setSingleLine(true);
        serverInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        serverInput.setText(serverUrl);
        root.addView(serverInput, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        Button connectButton = new Button(this);
        connectButton.setText("连接");
        connectButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                String normalized = normalizeServerUrl(serverInput.getText().toString());
                if (normalized.isEmpty()) {
                    Toast.makeText(MainActivity.this, "请输入有效的 CueTall 服务地址", Toast.LENGTH_SHORT).show();
                    return;
                }
                serverUrl = normalized;
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_SERVER, normalized).apply();
                showWebView(normalized);
            }
        });
        LinearLayout.LayoutParams buttonLayout = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        buttonLayout.topMargin = dp(16);
        root.addView(connectButton, buttonLayout);

        TextView hint = new TextView(this);
        hint.setText("例如：http://192.168.1.10:8766\n也支持已配置反向代理的 https:// 地址");
        hint.setTextSize(13);
        hint.setTextColor(Color.parseColor("#86868B"));
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(0, dp(16), 0, 0);
        root.addView(hint);

        setContentView(root);
    }

    private void showWebView(String url) {
        showingSetup = false;
        if (webView == null) {
            webView = new WebView(this);
            webView.setLayoutParams(new ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            webView.setBackgroundColor(Color.parseColor("#16100B"));

            WebSettings settings = webView.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setDatabaseEnabled(true);
            settings.setLoadWithOverviewMode(true);
            settings.setUseWideViewPort(true);
            settings.setMediaPlaybackRequiresUserGesture(false);
            settings.setAllowFileAccess(false);
            CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);
            WebView.setWebContentsDebuggingEnabled(false);

            webView.setWebViewClient(new CueWebViewClient());
            webView.setWebChromeClient(new WebChromeClient() {
                @Override
                public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                 FileChooserParams fileChooserParams) {
                    if (filePathCallback != null) {
                        filePathCallback.onReceiveValue(null);
                    }
                    filePathCallback = callback;
                    try {
                        startActivityForResult(fileChooserParams.createIntent(), REQUEST_FILE_CHOOSER);
                        return true;
                    } catch (Exception exception) {
                        filePathCallback = null;
                        Toast.makeText(MainActivity.this, "无法打开文件选择器", Toast.LENGTH_SHORT).show();
                        return false;
                    }
                }
            });
            webView.setDownloadListener((downloadUrl, userAgent, contentDisposition, mimetype, contentLength) -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(downloadUrl)));
                } catch (ActivityNotFoundException exception) {
                    Toast.makeText(MainActivity.this, "无法打开下载链接", Toast.LENGTH_SHORT).show();
                }
            });
        }
        if (webView.getParent() instanceof ViewGroup) {
            ((ViewGroup) webView.getParent()).removeView(webView);
        }
        setContentView(webView);
        webView.loadUrl(url);
    }

    private String normalizeServerUrl(String raw) {
        if (raw == null) {
            return "";
        }
        String value = raw.trim();
        if (value.isEmpty()) {
            return "";
        }
        boolean hadScheme = value.matches("(?i)^https?://.*");
        if (!hadScheme) {
            value = "http://" + value;
        }
        Uri uri = Uri.parse(value);
        String host = uri.getHost();
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        if (host == null || host.isEmpty() || (!"http".equals(scheme) && !"https".equals(scheme))) {
            return "";
        }
        int port = uri.getPort();
        if (!hadScheme && port == -1) {
            port = 8766;
        }
        String hostPart = host.contains(":") && !host.startsWith("[") ? "[" + host + "]" : host;
        String path = uri.getEncodedPath() == null ? "" : uri.getEncodedPath();
        while (path.endsWith("/")) {
            path = path.substring(0, path.length() - 1);
        }
        StringBuilder result = new StringBuilder();
        result.append(scheme).append("://").append(hostPart);
        if (port != -1) {
            result.append(":").append(port);
        }
        result.append(path);
        if (uri.getEncodedQuery() != null && !uri.getEncodedQuery().isEmpty()) {
            result.append("?").append(uri.getEncodedQuery());
        }
        return result.toString();
    }

    private boolean handleUrl(Uri uri) {
        if (uri == null) {
            return false;
        }
        String scheme = uri.getScheme();
        if (scheme == null) {
            return false;
        }
        String lower = scheme.toLowerCase(Locale.ROOT);
        if ("http".equals(lower) || "https".equals(lower) || "about".equals(lower)
                || "data".equals(lower) || "blob".equals(lower)) {
            return false;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException exception) {
            Toast.makeText(this, "没有可处理该链接的应用", Toast.LENGTH_SHORT).show();
        }
        return true;
    }

    private class CueWebViewClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return handleUrl(request.getUrl());
        }

        @Override
        @SuppressWarnings("deprecation")
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            return handleUrl(Uri.parse(url));
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            super.onReceivedError(view, request, error);
            if (request.isForMainFrame()) {
                CharSequence description = error == null ? "" : error.getDescription();
                Toast.makeText(MainActivity.this,
                        "无法连接 CueTall 服务：" + description + "，可使用菜单刷新或更换服务器",
                        Toast.LENGTH_LONG).show();
            }
        }
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(Menu.NONE, MENU_REFRESH, Menu.NONE, "刷新");
        menu.add(Menu.NONE, MENU_CHANGE_SERVER, Menu.NONE, "更换服务器");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        int itemId = item.getItemId();
        if (itemId == MENU_REFRESH) {
            if (!showingSetup && webView != null) {
                webView.reload();
            }
            return true;
        }
        if (itemId == MENU_CHANGE_SERVER) {
            showSetupView();
            return true;
        }
        return super.onOptionsItemSelected(item);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQUEST_FILE_CHOOSER) {
            if (filePathCallback != null) {
                Uri[] results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
                filePathCallback.onReceiveValue(results);
                filePathCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (!showingSetup && webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (webView != null) {
            webView.onPause();
        }
        CookieManager.getInstance().flush();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
        }
    }

    @Override
    protected void onDestroy() {
        if (filePathCallback != null) {
            filePathCallback.onReceiveValue(null);
            filePathCallback = null;
        }
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
