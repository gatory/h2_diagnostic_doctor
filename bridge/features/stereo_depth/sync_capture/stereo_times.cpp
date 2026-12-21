// How far apart in time the two head eyes take their pictures, measured by the cameras themselves.
//
// Opens Argus sensors 0 (left eye) and 1 (right eye) in ONE capture session, so both are driven together, and reads
// each picture's own timestamps from its metadata (not when it reached us):
//   - sensor timestamp: when the picture's first data came off the sensor (ns, ICaptureMetadata)
//   - start-of-frame TSC: the same moment on the Thor's hardware clock (Ext::SensorTimestampTsc). In a session with
//     two sensors, each picture's metadata holds BOTH sensors' start times: Tsc = the first sensor's, Tsc2 = the
//     second's. NVIDIA's syncStereo compares left Tsc with right Tsc2, and so do we. (A first version compared
//     left Tsc with right Tsc and got exactly 0: the same number twice.)
// Pairs a left and a right picture whose start times are closest, prints the first few pairs, then a summary:
// the gap between the eyes (median, 95th percentile, largest) and how many pictures each eye dropped.
// cuVSLAM needs the gap under 0.1 ms (100 us).
//
// Reads only. Stop the camera relay first: only one program can use the cameras.
//
//   ./stereo_times            # 10 s
//   ./stereo_times 30         # 30 s
//
// Based on NVIDIA's argus/samples/syncStereo (which needs a "stereo module" our device tree doesn't declare).

#include <Argus/Argus.h>
#include <Argus/Ext/SensorTimestampTsc.h>
#include <EGLStream/EGLStream.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace Argus;
using namespace EGLStream;

static const uint64_t ACQUIRE_TIMEOUT_NS = 2000000000ULL;   // 2 s: a camera that sends nothing for this long is stuck
static const int PAIRS_PRINTED = 10;
static const uint32_t FIFO_LENGTH = 4;

struct Shot {
    uint64_t number = 0;       // the frame counter of that eye
    uint64_t sensor_ns = 0;    // ICaptureMetadata::getSensorTimestamp
    uint64_t sof_tsc_ns = 0;   // start of frame, hardware clock, first sensor of the session (0 if not given)
    uint64_t sof_tsc2_ns = 0;  // the same for the second sensor
    uint64_t eof_tsc_ns = 0;   // end of frame, first sensor
    Frame* frame = nullptr;
};

static bool take(IFrameConsumer* consumer, const char* eye, Shot* shot) {
    Status status;
    Frame* frame = consumer->acquireFrame(ACQUIRE_TIMEOUT_NS, &status);
    if (!frame) {
        fprintf(stderr, "%s eye: no picture in 2 s (status %d)\n", eye, static_cast<int>(status));
        return false;
    }
    IFrame* iFrame = interface_cast<IFrame>(frame);
    const CaptureMetadata* metadata = interface_cast<IArgusCaptureMetadata>(frame)->getMetadata();
    const ICaptureMetadata* iMetadata = interface_cast<const ICaptureMetadata>(metadata);
    const Ext::ISensorTimestampTsc* iTsc = interface_cast<const Ext::ISensorTimestampTsc>(metadata);
    shot->frame = frame;
    shot->number = iFrame->getNumber();
    shot->sensor_ns = iMetadata ? iMetadata->getSensorTimestamp() : 0;
    shot->sof_tsc_ns = iTsc ? iTsc->getSensorSofTimestampTsc() : 0;
    shot->sof_tsc2_ns = iTsc ? iTsc->getSensorSofTimestampTsc2() : 0;
    shot->eof_tsc_ns = iTsc ? iTsc->getSensorEofTimestampTsc() : 0;
    return true;
}

static void release(Shot* shot) {
    if (shot->frame) interface_cast<IFrame>(shot->frame)->releaseFrame();
    shot->frame = nullptr;
}

static double gap_us(uint64_t a, uint64_t b) {
    return (a > b ? a - b : b - a) / 1000.0;
}

static double percentile(std::vector<double> values, double share) {
    if (values.empty()) return 0;
    std::sort(values.begin(), values.end());
    return values[std::min(values.size() - 1, static_cast<size_t>(share * values.size()))];
}

int main(int argc, char** argv) {
    const int seconds = argc > 1 ? std::atoi(argv[1]) : 10;

    UniqueObj<CameraProvider> provider(CameraProvider::create());
    ICameraProvider* iProvider = interface_cast<ICameraProvider>(provider);
    if (!iProvider) { fprintf(stderr, "can't start Argus (is nvargus-daemon running?)\n"); return 1; }
    printf("Argus %s\n", iProvider->getVersion().c_str());

    std::vector<CameraDevice*> devices;
    iProvider->getCameraDevices(&devices);
    printf("cameras found: %zu\n", devices.size());
    if (devices.size() < 2) { fprintf(stderr, "need sensors 0 and 1\n"); return 1; }
    std::vector<CameraDevice*> eyes = {devices[0], devices[1]};

    std::vector<SensorMode*> modes;
    interface_cast<ICameraProperties>(eyes[0])->getBasicSensorModes(&modes);
    if (modes.empty()) { fprintf(stderr, "sensor 0 has no modes\n"); return 1; }
    ISensorMode* iMode = interface_cast<ISensorMode>(modes[0]);
    const Size2D<uint32_t> size = iMode->getResolution();
    printf("sensor mode 0: %u x %u, frame %.2f ms\n", size.width(), size.height(),
           iMode->getFrameDurationRange().min() / 1e6);

    Status status;
    UniqueObj<CaptureSession> session(iProvider->createCaptureSession(eyes, &status));
    ICaptureSession* iSession = interface_cast<ICaptureSession>(session);
    if (!iSession) { fprintf(stderr, "can't open both eyes in one session (status %d)\n", static_cast<int>(status)); return 1; }

    UniqueObj<OutputStreamSettings> settings(iSession->createOutputStreamSettings(STREAM_TYPE_EGL));
    IOutputStreamSettings* iSettings = interface_cast<IOutputStreamSettings>(settings);
    IEGLOutputStreamSettings* iEglSettings = interface_cast<IEGLOutputStreamSettings>(settings);
    iEglSettings->setPixelFormat(PIXEL_FMT_YCbCr_420_888);
    iEglSettings->setResolution(size);
    iEglSettings->setMetadataEnable(true);
    iEglSettings->setMode(EGL_STREAM_MODE_FIFO);
    iEglSettings->setFifoLength(FIFO_LENGTH);

    UniqueObj<OutputStream> streams[2];
    UniqueObj<FrameConsumer> consumers[2];
    IFrameConsumer* iConsumers[2];
    for (int eye = 0; eye < 2; ++eye) {
        iSettings->setCameraDevice(eyes[eye]);
        streams[eye].reset(iSession->createOutputStream(settings.get()));
        consumers[eye].reset(FrameConsumer::create(streams[eye].get()));
        iConsumers[eye] = interface_cast<IFrameConsumer>(consumers[eye]);
        if (!iConsumers[eye]) { fprintf(stderr, "can't read eye %d\n", eye); return 1; }
    }

    UniqueObj<Request> request(iSession->createRequest());
    IRequest* iRequest = interface_cast<IRequest>(request);
    iRequest->enableOutputStream(streams[0].get());
    iRequest->enableOutputStream(streams[1].get());
    if (iSession->repeat(request.get()) != STATUS_OK) { fprintf(stderr, "can't start capturing\n"); return 1; }

    const double frame_us = iMode->getFrameDurationRange().min() / 1000.0;
    std::vector<double> gaps_sensor, gaps_tsc;
    uint64_t skipped[2] = {0, 0}, last_number[2] = {0, 0}, unpaired = 0;
    bool have_tsc = true;
    Shot left, right;
    const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(seconds);
    printf("\nraw timestamps of the first pairs (ns, last 9 digits), to see which ones differ:\n");
    printf("%6s %10s %10s %10s %10s | %10s %10s %10s %10s\n", "pair", "L sensor", "L sof", "L sof2", "L eof",
           "R sensor", "R sof", "R sof2", "R eof");

    bool ok = take(iConsumers[0], "left", &left) && take(iConsumers[1], "right", &right);
    while (ok && std::chrono::steady_clock::now() < end) {
        // The older picture has no partner if they're more than half a frame apart: drop it, take that eye's next.
        if (gap_us(left.sensor_ns, right.sensor_ns) > frame_us / 2) {
            ++unpaired;
            if (left.sensor_ns < right.sensor_ns) { release(&left); ok = take(iConsumers[0], "left", &left); }
            else { release(&right); ok = take(iConsumers[1], "right", &right); }
            continue;
        }
        Shot* both[2] = {&left, &right};
        for (int eye = 0; eye < 2; ++eye) {
            if (last_number[eye] && both[eye]->number > last_number[eye] + 1)
                skipped[eye] += both[eye]->number - last_number[eye] - 1;
            last_number[eye] = both[eye]->number;
        }
        const double gap = gap_us(left.sensor_ns, right.sensor_ns);
        gaps_sensor.push_back(gap);
        have_tsc = have_tsc && left.sof_tsc_ns && right.sof_tsc2_ns;
        const double gap_tsc = have_tsc ? gap_us(left.sof_tsc_ns, right.sof_tsc2_ns) : -1;
        if (have_tsc) gaps_tsc.push_back(gap_tsc);
        if (static_cast<int>(gaps_sensor.size()) <= PAIRS_PRINTED) {
            const unsigned long long digits = 1000000000ULL;
            printf("%6zu %10llu %10llu %10llu %10llu | %10llu %10llu %10llu %10llu   gap(L sof, R sof2) %.1f us\n",
                   gaps_sensor.size(), left.sensor_ns % digits, left.sof_tsc_ns % digits, left.sof_tsc2_ns % digits,
                   left.eof_tsc_ns % digits, right.sensor_ns % digits, right.sof_tsc_ns % digits,
                   right.sof_tsc2_ns % digits, right.eof_tsc_ns % digits, gap_tsc);
        }
        release(&left);
        release(&right);
        ok = take(iConsumers[0], "left", &left) && take(iConsumers[1], "right", &right);
    }
    release(&left);
    release(&right);
    iSession->stopRepeat();
    iSession->waitForIdle();

    printf("\n%zu pairs in %d s (%.1f pairs/s); unpaired pictures dropped: %llu; skipped frames left %llu, right %llu\n",
           gaps_sensor.size(), seconds, gaps_sensor.size() / static_cast<double>(seconds),
           (unsigned long long)unpaired, (unsigned long long)skipped[0], (unsigned long long)skipped[1]);
    printf("gap between the eyes, sensor timestamp: median %.1f us, 95%% %.1f us, largest %.1f us\n",
           percentile(gaps_sensor, 0.5), percentile(gaps_sensor, 0.95), percentile(gaps_sensor, 1.0));
    if (have_tsc && !gaps_tsc.empty())
        printf("gap between the eyes, start of frame (left Tsc vs right Tsc2): median %.1f us, 95%% %.1f us, largest %.1f us\n",
               percentile(gaps_tsc, 0.5), percentile(gaps_tsc, 0.95), percentile(gaps_tsc, 1.0));
    else
        printf("start-of-frame TSC2: not given by this driver (can't measure the second sensor separately)\n");
    if (have_tsc && !gaps_tsc.empty())
        printf("cuVSLAM wants under 100 us (start of frame, 95%%): %s\n", percentile(gaps_tsc, 0.95) < 100 ? "YES" : "NO");
    return ok || gaps_sensor.size() ? 0 : 1;
}
