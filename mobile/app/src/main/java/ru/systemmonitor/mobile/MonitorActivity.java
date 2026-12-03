package ru.systemmonitor.mobile;

import android.app.Activity;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.TextView;
import com.google.gson.JsonParseException;
import com.google.gson.stream.MalformedJsonException;
import java.io.IOException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import okhttp3.HttpUrl;
import retrofit2.Call;
import retrofit2.Callback;
import retrofit2.Response;

public final class MonitorActivity extends Activity {
    private static final int CONNECTED = 0xff08735f;
    private static final int DISCONNECTED = 0xff963b3b;
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm:ss");
    private final Handler timer = new Handler(Looper.getMainLooper());
    private final Runnable scheduledRefresh = this::refreshStatus;

    private SharedPreferences preferences;
    private boolean started;
    private boolean settingsOpen;
    private LanApi api;
    private Call<LanApi.Snapshot> statusCall;
    private Call<LanApi.Health> checkCall;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_monitor);
        preferences = getSharedPreferences("connection", MODE_PRIVATE);
        input(R.id.host).setText(preferences.getString("host", ""));
        input(R.id.port).setText(String.valueOf(preferences.getInt("port", 8080)));
        input(R.id.interval).setText(String.valueOf(preferences.getInt("interval", 5)));
        try {
            api = LanApi.connect(readSettings().url);
        } catch (IllegalArgumentException ignored) {
            // Настройки подключения проверяются перед первым запросом.
        }
        findViewById(R.id.nav_monitor).setOnClickListener(view -> showPage(false));
        findViewById(R.id.nav_settings).setOnClickListener(view -> showPage(true));
        findViewById(R.id.refresh).setOnClickListener(view -> refreshStatus());
        findViewById(R.id.test_connection).setOnClickListener(view -> checkConnection());
        findViewById(R.id.save).setOnClickListener(view -> saveSettings());
        showPage(state != null && state.getBoolean("settings"));
    }

    @Override protected void onStart() {
        super.onStart();
        started = true;
        refreshStatus();
    }

    @Override protected void onStop() {
        started = false;
        cancelStatus();
        cancelCheck();
        super.onStop();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("settings", settingsOpen);
        super.onSaveInstanceState(state);
    }

    private void showPage(boolean settings) {
        settingsOpen = settings;
        findViewById(R.id.settings_page).setVisibility(settings ? View.VISIBLE : View.GONE);
        findViewById(R.id.monitor_page).setVisibility(settings ? View.GONE : View.VISIBLE);
        text(R.id.screen_title).setText(settings ? "Настройки подключения" : "Мониторинг");
        highlight(R.id.nav_monitor, !settings);
        highlight(R.id.nav_settings, settings);
        if (settings) {
            cancelStatus();
        } else {
            cancelCheck();
            refreshStatus();
        }
    }

    private void highlight(int id, boolean selected) {
        Button button = findViewById(id);
        button.setBackgroundTintList(ColorStateList.valueOf(selected ? 0xff087e75 : 0xffd9e7e7));
        button.setTextColor(selected ? 0xffffffff : 0xff183d4a);
        button.setSelected(selected);
    }

    private void refreshStatus() {
        timer.removeCallbacks(scheduledRefresh);
        if (!started || settingsOpen || statusCall != null) {
            return;
        }
        if (api == null) {
            showUnavailable("Укажите адрес и сохраните настройки.");
            return;
        }
        text(R.id.connection).setText("Получение показателей…");
        text(R.id.connection).setTextColor(0xff47616a);
        findViewById(R.id.refresh).setEnabled(false);
        statusCall = api.status();
        statusCall.enqueue(new Callback<LanApi.Snapshot>() {
            @Override public void onResponse(Call<LanApi.Snapshot> call, Response<LanApi.Snapshot> response) {
                if (call != statusCall) {
                    return;
                }
                LanApi.Snapshot sample = response.body();
                if (!response.isSuccessful()) {
                    showUnavailable(response.code() == 503 ? "Ожидается первый замер." : serverError(response.code()));
                } else if (sample == null || !sample.isValid()) {
                    showUnavailable("Сервер прислал некорректные данные.");
                } else {
                    showSample(sample);
                }
                finishStatus();
            }

            @Override public void onFailure(Call<LanApi.Snapshot> call, Throwable error) {
                if (call == statusCall) {
                    showUnavailable(describe(error));
                    finishStatus();
                }
            }
        });
    }

    private void finishStatus() {
        statusCall = null;
        findViewById(R.id.refresh).setEnabled(true);
        if (started && !settingsOpen) {
            timer.postDelayed(scheduledRefresh, preferences.getInt("interval", 5) * 1000L);
        }
    }

    private void cancelStatus() {
        timer.removeCallbacks(scheduledRefresh);
        if (statusCall != null) {
            statusCall.cancel();
            statusCall = null;
        }
        findViewById(R.id.refresh).setEnabled(true);
    }

    private void showSample(LanApi.Snapshot sample) {
        text(R.id.computer).setText(sample.computerName);
        text(R.id.connection).setText("Подключено");
        text(R.id.connection).setTextColor(CONNECTED);
        metric(R.id.cpu_value, R.id.cpu_bar, sample.cpu.usagePercent);
        metric(R.id.memory_value, R.id.memory_bar, sample.memory.usagePercent);
        metric(R.id.disk_value, R.id.disk_bar, sample.disk == null ? null : sample.disk.usagePercent);
        text(R.id.updated).setText("Получено " + LocalDateTime.now().format(TIME));
    }

    private void showUnavailable(String message) {
        text(R.id.computer).setText("Компьютер");
        text(R.id.connection).setText(message);
        text(R.id.connection).setTextColor(DISCONNECTED);
        metric(R.id.cpu_value, R.id.cpu_bar, null);
        metric(R.id.memory_value, R.id.memory_bar, null);
        metric(R.id.disk_value, R.id.disk_bar, null);
        text(R.id.updated).setText("");
    }

    private void metric(int valueId, int barId, Float percent) {
        text(valueId).setText(percent == null ? "—" : String.format(Locale.getDefault(), "%.1f %%", percent));
        ProgressBar bar = findViewById(barId);
        bar.setProgress(percent == null ? 0 : Math.round(percent), true);
    }

    private void checkConnection() {
        cancelCheck();
        try {
            checkCall = LanApi.connect(readSettings().url).health();
        } catch (IllegalArgumentException error) {
            settingsFeedback(error.getMessage(), DISCONNECTED);
            return;
        }
        settingsFeedback("Проверка подключения…", 0xff47616a);
        checkCall.enqueue(new Callback<LanApi.Health>() {
            @Override public void onResponse(Call<LanApi.Health> call, Response<LanApi.Health> response) {
                if (call != checkCall) {
                    return;
                }
                checkCall = null;
                if (!response.isSuccessful()) {
                    settingsFeedback(serverError(response.code()), DISCONNECTED);
                } else if (response.body() != null && "ok".equals(response.body().status)) {
                    settingsFeedback("Сервер доступен.", CONNECTED);
                } else {
                    settingsFeedback("Сервер прислал некорректные данные.", DISCONNECTED);
                }
            }

            @Override public void onFailure(Call<LanApi.Health> call, Throwable error) {
                if (call == checkCall) {
                    checkCall = null;
                    settingsFeedback(describe(error), DISCONNECTED);
                }
            }
        });
    }

    private void cancelCheck() {
        if (checkCall != null) {
            checkCall.cancel();
            checkCall = null;
        }
    }

    private void saveSettings() {
        try {
            Connection settings = readSettings();
            cancelCheck();
            api = LanApi.connect(settings.url);
            preferences.edit().putString("host", input(R.id.host).getText().toString().trim())
                    .putInt("port", settings.url.port()).putInt("interval", settings.seconds).apply();
            settingsFeedback("Настройки сохранены.", CONNECTED);
            showPage(false);
        } catch (IllegalArgumentException error) {
            settingsFeedback(error.getMessage(), DISCONNECTED);
        }
    }

    private Connection readSettings() {
        String host = input(R.id.host).getText().toString().trim();
        if (host.isEmpty() || host.contains("/") || host.contains("@") || host.contains("?") || host.contains("#")) {
            throw new IllegalArgumentException("Введите IP-адрес или имя компьютера.");
        }
        int port = parseNumber(input(R.id.port), 65535, "Порт должен быть целым числом от 1 до 65535.");
        int seconds = parseNumber(input(R.id.interval), 300, "Интервал должен быть целым числом от 1 до 300 секунд.");
        try {
            return new Connection(new HttpUrl.Builder().scheme("http").host(host).port(port).build(), seconds);
        } catch (IllegalArgumentException error) {
            throw new IllegalArgumentException("Проверьте адрес компьютера.");
        }
    }

    private static int parseNumber(EditText field, int maximum, String message) {
        try {
            int value = Integer.parseInt(field.getText().toString().trim());
            if (value >= 1 && value <= maximum) {
                return value;
            }
        } catch (NumberFormatException ignored) {
            // Сообщение одинаково для пустого поля и значения вне диапазона.
        }
        throw new IllegalArgumentException(message);
    }

    private static String serverError(int status) {
        return "Сервер вернул код " + status + ".";
    }

    private static String describe(Throwable error) {
        if (error instanceof SocketTimeoutException) {
            return "Время ожидания ответа истекло.";
        }
        if (error instanceof UnknownHostException) {
            return "Имя компьютера не найдено. Проверьте адрес и сеть.";
        }
        if (error instanceof JsonParseException || error instanceof MalformedJsonException) {
            return "Сервер прислал некорректные данные.";
        }
        if (error instanceof IOException) {
            return "Сервер недоступен. Проверьте сеть, адрес и порт.";
        }
        return "Не удалось получить показатели.";
    }

    private void settingsFeedback(String message, int color) {
        text(R.id.settings_feedback).setText(message);
        text(R.id.settings_feedback).setTextColor(color);
    }

    private EditText input(int id) {
        return findViewById(id);
    }

    private TextView text(int id) {
        return findViewById(id);
    }

    private static final class Connection {
        final HttpUrl url;
        final int seconds;

        Connection(HttpUrl url, int seconds) {
            this.url = url;
            this.seconds = seconds;
        }
    }
}
