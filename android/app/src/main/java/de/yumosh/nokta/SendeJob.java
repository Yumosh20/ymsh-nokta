package de.yumosh.nokta;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Versucht es im WLAN alle 15 Minuten, solange etwas zu übertragen ist. */
public class SendeJob extends JobService {
    private static final int NR = 7;

    static void plane(Context c) {
        JobScheduler s = c.getSystemService(JobScheduler.class);
        boolean noetig = Sender.pc(c) != null && Lager.offen(c);
        if (!noetig) s.cancel(NR);
        else if (s.getPendingJob(NR) == null)
            s.schedule(new JobInfo.Builder(NR, new ComponentName(c, SendeJob.class)).setPeriodic(15 * 60_000L).setPersisted(true)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED).build());
    }

    @Override public boolean onStartJob(JobParameters p) {
        Sender.los(this, () -> {
            jobFinished(p, false);
            if (!Lager.offen(this)) plane(this);
        });
        return true;
    }

    @Override public boolean onStopJob(JobParameters p) { return false; }
}
