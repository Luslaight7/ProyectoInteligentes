package mx.inventariointeligente.pushdemo;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.google.android.gms.common.api.ApiException;
import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;

public final class MainActivity extends Activity {
    private TextView status;
    private Button copy;
    private SharedPreferences prefs;
    private boolean registrationFailed;
    private boolean useFid;
    private final SharedPreferences.OnSharedPreferenceChangeListener listener =
            (preferences, key) -> refresh();

    @Override
    public void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = getSharedPreferences("installation", MODE_PRIVATE);
        try {
            useFid = getPackageManager().getApplicationInfo(getPackageName(), PackageManager.GET_META_DATA)
                    .metaData.getBoolean("firebase_messaging_installation_id_enabled", true);
        } catch (PackageManager.NameNotFoundException error) {
            throw new IllegalStateException(error);
        }
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel("inventario", "Abastecimiento", NotificationManager.IMPORTANCE_HIGH));

        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * getResources().getDisplayMetrics().density);
        layout.setPadding(padding, padding * 2, padding, padding);
        status = new TextView(this);
        status.setTextSize(18);
        layout.addView(status);
        copy = new Button(this);
        copy.setText(useFid ? "Copiar FID" : "Copiar token de prueba");
        copy.setOnClickListener(view -> {
            String target = prefs.getString(useFid ? "fid" : "token", "");
            getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("Registro Firebase", target));
        });
        layout.addView(copy);
        Button retry = new Button(this);
        retry.setText("Reintentar registro");
        retry.setOnClickListener(view -> register());
        layout.addView(retry);
        setContentView(layout);

        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        register();
    }

    @Override
    protected void onStart() {
        super.onStart();
        prefs.registerOnSharedPreferenceChangeListener(listener);
        refresh();
    }

    @Override
    protected void onStop() {
        prefs.unregisterOnSharedPreferenceChangeListener(listener);
        super.onStop();
    }

    private void refresh() {
        String target = prefs.getString(useFid ? "fid" : "token", "");
        copy.setEnabled(!target.isEmpty());
        if (FirebaseApp.getApps(this).isEmpty()) {
            status.setText("Falta la configuración de Firebase.");
        } else if (target.isEmpty() && registrationFailed) {
            status.setText("Firebase no confirmó el registro. Pulsa Reintentar registro.");
        } else if (target.isEmpty()) {
            status.setText("Esperando el registro de esta instalación en Firebase.");
        } else {
            status.setText("Instalación registrada.\nMétodo: " + (useFid ? "FID" : "token de compatibilidad"));
        }
    }

    private void register() {
        if (FirebaseApp.getApps(this).isEmpty()) {
            return;
        }
        registrationFailed = false;
        refresh();
        FirebaseMessaging messaging = FirebaseMessaging.getInstance();
        if (!useFid) {
            messaging.getToken().addOnSuccessListener(this,
                    token -> prefs.edit().putString("token", token).apply()).addOnFailureListener(this, this::registrationFailed);
        } else {
            messaging.register().addOnFailureListener(this, this::registrationFailed);
        }
    }

    private void registrationFailed(Exception error) {
        registrationFailed = true;
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            String message = cause.getMessage();
            String code = message != null && message.matches("[A-Z][A-Z_0-9]{3,40}") ? message : "";
            if (cause instanceof ApiException) {
                code = Integer.toString(((ApiException) cause).getStatusCode());
            }
            Log.w("InventarioPushSmoke", "Fallo de registro: " + cause.getClass().getSimpleName() + " " + code);
        }
        refresh();
    }
}
