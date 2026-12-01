import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.LinkedHashMap;
import java.util.Map;
import org.apache.spark.SparkConf;
import org.apache.spark.scheduler.SparkListener;
import org.apache.spark.scheduler.SparkListenerApplicationEnd;
import org.apache.spark.scheduler.SparkListenerExecutorAdded;
import org.apache.spark.scheduler.SparkListenerExecutorRemoved;
import org.apache.spark.scheduler.SparkListenerStageSubmitted;
import org.apache.spark.scheduler.SparkListenerTaskEnd;

/** Records Spark scheduler events without requiring Hadoop permission tools. */
public final class ProjectSparkListener extends SparkListener {
    private final ObjectMapper mapper = new ObjectMapper();
    private final BufferedWriter writer;

    public ProjectSparkListener(SparkConf conf) throws IOException {
        writer = Files.newBufferedWriter(Path.of(conf.get("spark.project.tracePath")),
                StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE);
    }

    private synchronized void write(String kind, Object... pairs) {
        Map<String, Object> event = new LinkedHashMap<>();
        event.put("kind", kind);
        for (int i = 0; i < pairs.length; i += 2) {
            event.put((String) pairs[i], pairs[i + 1]);
        }
        try {
            writer.write(mapper.writeValueAsString(event));
            writer.newLine();
            writer.flush();
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        }
    }

    @Override
    public void onExecutorAdded(SparkListenerExecutorAdded event) {
        write("executor_added", "id", event.executorId(), "host", event.executorInfo().executorHost(),
                "cores", event.executorInfo().totalCores(), "time_ms", event.time());
    }

    @Override
    public void onExecutorRemoved(SparkListenerExecutorRemoved event) {
        write("executor_removed", "id", event.executorId(), "reason", event.reason(), "time_ms", event.time());
    }

    @Override
    public void onStageSubmitted(SparkListenerStageSubmitted event) {
        var stage = event.stageInfo();
        write("stage_submitted", "stage", stage.stageId(), "attempt", stage.attemptNumber(),
                "name", stage.name(), "tasks", stage.numTasks());
    }

    @Override
    public void onTaskEnd(SparkListenerTaskEnd event) {
        var task = event.taskInfo();
        String reason = event.reason().getClass().getSimpleName().replace("$", "");
        if ("Success".equals(reason)) {
            write("task_end", "id", task.taskId(), "executor", task.executorId(), "stage", event.stageId(),
                    "partition", task.index(), "attempt", task.attemptNumber(), "status", reason,
                    "launch_ms", task.launchTime(), "finish_ms", task.finishTime());
        } else {
            write("task_end", "id", task.taskId(), "executor", task.executorId(), "stage", event.stageId(),
                    "partition", task.index(), "attempt", task.attemptNumber(), "status", reason,
                    "launch_ms", task.launchTime(), "finish_ms", task.finishTime(), "reason", event.reason().toString());
        }
    }

    @Override
    public synchronized void onApplicationEnd(SparkListenerApplicationEnd event) {
        write("application_end", "time_ms", event.time());
        try {
            writer.close();
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        }
    }
}
