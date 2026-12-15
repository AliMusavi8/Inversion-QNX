# Evaluate Inversion in five minutes

## First minute · Find the delay

Open the [recorded workbench](https://alimusavi8.github.io/Inversion-QNX/) and select **Missed deadline**. Click **Worst baseline**. In the upper timeline, the control task runs while navigation still holds the mutex that brake needs. Compare brake's wake delay with its lock wait in the table. Which one accounts for the missed deadline?

## Second minute · Change one variable

Select **Priority inheritance** to inspect the other half of that experiment. The control task now runs after brake completes. The brake thread still needs navigation to finish its remaining work, so the lock wait stays above zero. Both modes ran the same 10 ms control workload.

## Third minute · Test the explanation

Select **Hidden inversion**. The 2 ms workload produced 100 observed inversions and zero deadline misses with inheritance off. Select **Normal operation**. Both miss counts are still zero, but the interference is gone. A detector based solely on a deadline threshold would miss this distinction.

Select **Insufficient budget** and switch the diagnosis between modes. Both miss the 100 µs deadline with zero inversions. The lock owner alone needs 350 µs. What would you change first?

## Fourth minute · Find the first miss

Open [Workload sweep](https://alimusavi8.github.io/Inversion-QNX/#sweep). Select 4.5 ms and 4.75 ms. The baseline goes from zero to 25 misses. Check the inherited mode at 10 ms, then export the sweep CSV. These measurements bracket the first observed miss in this run.

Return to **Trial diagnosis** and choose **Missed deadline**.

Click **Export CSV** to get both modes and **Guest log** to see the QNX console output. In a baseline row, check whether control starts after the lock request and ends before the owner's unlock marker. In the corresponding inheritance row, check whether control starts after brake finishes. Equal timestamps are possible at clock resolution. See [the classifier](../src/analysis.c) and [measurement definitions](ARCHITECTURE.md).

## Fifth minute · Reproduce the evidence

On a Linux host with Python 3 and a C compiler, run `make test replay regression-replay`. The verifier checks the archived reports against all 1,350 trials across four paired experiments and the 11-level sweep. Open `build/replay/index.html`. The public site and offline file use the same observations.

For a new experiment, follow [setup](SETUP_NOTES.md) and run `make live`. Open [the local workbench](http://127.0.0.1:8765/), select **Hidden inversion**, set the deadline to 1500 µs, and click **Run experiment**. Watch for the completed run label. Compare the new miss count to the recorded 5 ms case. Your timings will vary.

The guest is a QNX 8.0 x86-64 VM with one virtual CPU. The classifier uses application timestamps in a controlled scenario. [Scope and limitations](KNOWN_LIMITATIONS.md) explain what this establishes.
