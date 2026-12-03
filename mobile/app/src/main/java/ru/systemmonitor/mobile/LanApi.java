package ru.systemmonitor.mobile;

import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.concurrent.TimeUnit;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import retrofit2.Call;
import retrofit2.Retrofit;
import retrofit2.converter.gson.GsonConverterFactory;
import retrofit2.http.GET;

interface LanApi {
    @GET("api/status")
    Call<Snapshot> status();

    @GET("api/health")
    Call<Health> health();

    OkHttpClient CLIENT = new OkHttpClient.Builder()
            .connectTimeout(3, TimeUnit.SECONDS)
            .readTimeout(5, TimeUnit.SECONDS)
            .callTimeout(6, TimeUnit.SECONDS)
            .build();

    static LanApi connect(HttpUrl url) {
        return new Retrofit.Builder().baseUrl(url).client(CLIENT)
                .addConverterFactory(GsonConverterFactory.create()).build().create(LanApi.class);
    }

    class Snapshot {
        String computerName;
        String timestamp;
        Metric cpu;
        Metric memory;
        Metric disk;

        boolean isValid() {
            if (computerName == null || computerName.trim().isEmpty() || timestamp == null
                    || !Metric.isValid(cpu) || !Metric.isValid(memory) || (disk != null && !Metric.isValid(disk))) {
                return false;
            }
            try {
                OffsetDateTime.parse(timestamp);
                return true;
            } catch (DateTimeParseException exception) {
                return false;
            }
        }
    }

    class Metric {
        Float usagePercent;

        static boolean isValid(Metric value) {
            return value != null && value.usagePercent != null && Float.isFinite(value.usagePercent)
                    && value.usagePercent >= 0 && value.usagePercent <= 100;
        }
    }

    class Health {
        String status;
    }
}
