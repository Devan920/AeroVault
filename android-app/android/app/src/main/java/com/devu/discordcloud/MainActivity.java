package com.devu.discordcloud;

import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.webkit.WebView;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private static final int MATTE_DARK = Color.parseColor("#0B0C0E");

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        Window window = getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(MATTE_DARK));
            window.setStatusBarColor(MATTE_DARK);
            window.setNavigationBarColor(MATTE_DARK);

            View decor = window.getDecorView();
            decor.setBackgroundColor(MATTE_DARK);
            WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(window, decor);
            if (controller != null) {
                controller.setAppearanceLightStatusBars(false);
                controller.setAppearanceLightNavigationBars(false);
            }
        }

        if (getBridge() != null) {
            WebView webView = getBridge().getWebView();
            if (webView != null) {
                webView.setBackgroundColor(MATTE_DARK);
                webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
            }
        }
    }
}
