// Records a walk with the head stereo camera: synced grey pairs + the camera's own timestamps, for cuVSLAM.
//
// Same capture as stereo_times (Argus sensors 0 = left eye and 1 = right eye in ONE session, hardware-synced to a
// few microseconds), but keeps the pictures: the grey (Y) plane of each eye, halved to 1280 x 992 by averaging
// 2 x 2 pixels (--full keeps 2560 x 1984), every 3rd pair (--every; 10 pairs/s from the camera's 30), as PGM files.
// Writing happens in a second thread so the camera is never kept waiting; if the disk falls behind, pairs are
// dropped and counted rather than delaying capture.
//
// Folder (made by this program, must not exist yet):
//   walk.json                      size, binning, every, what the times mean
//   times.csv                      pair, t_ns, eye_gap_us, left_number, right_number
//   000000_left.pgm, 000000_right.pgm, ...
// t_ns = the left eye's start of frame on the Thor's hardware clock (Argus SensorTimestampTsc); always increasing.
//
// Reads only. Stop the camera relay first: only one program can use the cameras. Ctrl-C stops and keeps what's saved.
//
//   ./stereo_record ~/walks/office_loop            # until Ctrl-C (or 10 min)
//   ./stereo_record ~/walks/test 20 --every 1      # 20 s, every pair (30/s)

#include <Argus/Argus.h>
#include <Argus/Ext/SensorTimestampTsc.h>
#include <EGLStream/EGLStream.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <pthread.h>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using namespace Argus;
using namespace EGLStream;
namespace fs = std::filesystem;

static const uint64_t ACQUIRE_TIMEOUT_NS = 2000000000ULL;
static const uint32_t FIFO_LENGTH = 4;
static const size_t QUEUE_MAX = 30;            // pairs waiting for the disk (about 75 MB at half size)
static const int DEFAULT_SECONDS = 600;

static std::atomic<bool> g_stop{false};

// Ctrl-C is caught by one thread of ours, never by Argus's own threads: a signal landing in the middle of Argus's
// talk with nvargus-daemon breaks that connection ("Unexpected error in reading socket", seen 2026-12-21) and the
// program then hangs on the way out. So SIGINT/SIGTERM are blocked before Argus starts any thread (threads inherit
// the block) and this thread waits for them. The first stops the recording cleanly; a second quits at once.
static void catch_stop_signals() {
    static sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGINT);
    sigaddset(&signals, SIGTERM);
    pthread_sigmask(SIG_BLOCK, &signals, nullptr);
    std::thread([] {
        int signal_number = 0;
        sigwait(&signals, &signal_number);
        g_stop = true;
        fprintf(stderr, "\nstopping (Ctrl-C again to quit at once)\n");
        sigwait(&signals, &signal_number);
        _exit(130);
    }).detach();
}

struct Shot {
    uint64_t number = 0;
    uint64_t sof_ns = 0;       // this pair's start of frame, first sensor (left)
    uint64_t sof2_ns = 0;      // second sensor (right); the pair shares one metadata record
    Frame* frame = nullptr;
};

struct Pair {
    uint64_t index = 0, t_ns = 0, left_number = 0, right_number = 0;
    double gap_us = 0;
    std::vector<uint8_t> left, right;
};

struct Options {
    fs::path folder;
    int seconds = DEFAULT_SECONDS;
    int every = 3;
    int binning = 2;
};

static bool parse(int argc, char** argv, Options* options) {
    std::vector<std::string> plain;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--full") options->binning = 1;
        else if (arg == "--every" && i + 1 < argc) options->every = std::max(1, std::atoi(argv[++i]));
        else if (arg.rfind("--", 0) == 0) return false;
        else plain.push_back(arg);
    }
    if (plain.empty() || plain.size() > 2) return false;
    options->folder = plain[0];
    if (plain.size() == 2) options->seconds = std::atoi(plain[1].c_str());
    return options->seconds > 0;
}

static bool take(IFrameConsumer* consumer, const char* eye, Shot* shot) {
    Status status;
    Frame* frame = consumer->acquireFrame(ACQUIRE_TIMEOUT_NS, &status);
    if (!frame) {
        if (!g_stop) fprintf(stderr, "%s eye: no picture in 2 s (status %d)\n", eye, static_cast<int>(status));
        return false;
    }
    const CaptureMetadata* metadata = interface_cast<IArgusCaptureMetadata>(frame)->getMetadata();
    const Ext::ISensorTimestampTsc* iTsc = interface_cast<const Ext::ISensorTimestampTsc>(metadata);
    shot->frame = frame;
    shot->number = interface_cast<IFrame>(frame)->getNumber();
    shot->sof_ns = iTsc ? iTsc->getSensorSofTimestampTsc() : 0;
    shot->sof2_ns = iTsc ? iTsc->getSensorSofTimestampTsc2() : 0;
    return true;
}

static void release(Shot* shot) {
    if (shot->frame) interface_cast<IFrame>(shot->frame)->releaseFrame();
    shot->frame = nullptr;
}

// The grey plane of a picture, averaged over binning x binning pixels. False if Argus won't hand out the pixels.
static bool grey_plane(Frame* frame, int binning, uint32_t width, uint32_t height, std::vector<uint8_t>* out) {
    Image* image = interface_cast<IFrame>(frame)->getImage();
    IImage* iImage = interface_cast<IImage>(image);
    IImage2D* iImage2D = interface_cast<IImage2D>(image);
    if (!iImage || !iImage2D) return false;
    const uint8_t* y_plane = static_cast<const uint8_t*>(iImage->mapBuffer(static_cast<uint32_t>(0), nullptr));
    if (!y_plane) return false;
    const uint32_t stride = iImage2D->getStride(0);
    const uint32_t out_w = width / binning, out_h = height / binning;
    out->resize(static_cast<size_t>(out_w) * out_h);
    const int area = binning * binning;
    for (uint32_t y = 0; y < out_h; ++y) {
        uint8_t* row = out->data() + static_cast<size_t>(y) * out_w;
        for (uint32_t x = 0; x < out_w; ++x) {
            int sum = 0;
            for (int dy = 0; dy < binning; ++dy) {
                const uint8_t* source = y_plane + static_cast<size_t>(y * binning + dy) * stride + x * binning;
                for (int dx = 0; dx < binning; ++dx) sum += source[dx];
            }
            row[x] = static_cast<uint8_t>((sum + area / 2) / area);
        }
    }
    return true;
}

static bool write_pgm(const fs::path& path, const std::vector<uint8_t>& pixels, uint32_t width, uint32_t height) {
    FILE* file = fopen(path.c_str(), "wb");
    if (!file) return false;
    fprintf(file, "P5\n%u %u\n255\n", width, height);
    const bool ok = fwrite(pixels.data(), 1, pixels.size(), file) == pixels.size();
    return fclose(file) == 0 && ok;
}

class DiskWriter {
public:
    DiskWriter(const fs::path& folder, uint32_t width, uint32_t height)
        : folder_(folder), width_(width), height_(height), thread_(&DiskWriter::run, this) {}

    // False if the disk is behind and the pair was dropped.
    bool push(Pair&& pair) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (queue_.size() >= QUEUE_MAX) return false;
        queue_.push_back(std::move(pair));
        ready_.notify_one();
        return true;
    }

    uint64_t finish() {
        { std::lock_guard<std::mutex> lock(mutex_); done_ = true; }
        ready_.notify_one();
        thread_.join();
        return written_;
    }

    bool failed() const { return failed_; }

private:
    void run() {
        FILE* times = fopen((folder_ / "times.csv").c_str(), "w");
        if (!times) { failed_ = true; return; }
        fprintf(times, "pair,t_ns,eye_gap_us,left_number,right_number\n");
        while (true) {
            Pair pair;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                ready_.wait(lock, [&] { return done_ || !queue_.empty(); });
                if (queue_.empty()) break;
                pair = std::move(queue_.front());
                queue_.pop_front();
            }
            char stem[32];
            snprintf(stem, sizeof(stem), "%06llu", static_cast<unsigned long long>(pair.index));
            if (!write_pgm(folder_ / (std::string(stem) + "_left.pgm"), pair.left, width_, height_) ||
                !write_pgm(folder_ / (std::string(stem) + "_right.pgm"), pair.right, width_, height_)) {
                fprintf(stderr, "can't write pair %s (disk full?)\n", stem);
                failed_ = true;
                g_stop = true;
                break;
            }
            fprintf(times, "%llu,%llu,%.1f,%llu,%llu\n", static_cast<unsigned long long>(pair.index),
                    static_cast<unsigned long long>(pair.t_ns), pair.gap_us,
                    static_cast<unsigned long long>(pair.left_number),
                    static_cast<unsigned long long>(pair.right_number));
            fflush(times);
            ++written_;
        }
        fclose(times);
    }

    fs::path folder_;
    uint32_t width_, height_;
    std::mutex mutex_;
    std::condition_variable ready_;
    std::deque<Pair> queue_;
    bool done_ = false;
    std::atomic<bool> failed_{false};
    uint64_t written_ = 0;
    std::thread thread_;
};

int main(int argc, char** argv) {
    Options options;
    if (!parse(argc, argv, &options)) {
        fprintf(stderr, "usage: %s FOLDER [SECONDS] [--every N] [--full]\n", argv[0]);
        return 2;
    }
    if (fs::exists(options.folder)) {
        fprintf(stderr, "%s already exists: pick a new folder\n", options.folder.c_str());
        return 2;
    }
    catch_stop_signals();                       // before Argus starts its threads

    UniqueObj<CameraProvider> provider(CameraProvider::create());
    ICameraProvider* iProvider = interface_cast<ICameraProvider>(provider);
    if (!iProvider) { fprintf(stderr, "can't start Argus (is nvargus-daemon running?)\n"); return 1; }
    std::vector<CameraDevice*> devices;
    iProvider->getCameraDevices(&devices);
    if (devices.size() < 2) { fprintf(stderr, "need sensors 0 and 1, found %zu\n", devices.size()); return 1; }
    std::vector<CameraDevice*> eyes = {devices[0], devices[1]};

    std::vector<SensorMode*> modes;
    interface_cast<ICameraProperties>(eyes[0])->getBasicSensorModes(&modes);
    if (modes.empty()) { fprintf(stderr, "sensor 0 has no modes\n"); return 1; }
    const Size2D<uint32_t> size = interface_cast<ISensorMode>(modes[0])->getResolution();
    const uint32_t out_w = size.width() / options.binning, out_h = size.height() / options.binning;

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

    fs::create_directories(options.folder);
    {
        FILE* meta = fopen((options.folder / "walk.json").c_str(), "w");
        if (!meta) { fprintf(stderr, "can't write in %s\n", options.folder.c_str()); return 1; }
        fprintf(meta,
                "{\n  \"camera\": \"head stereo (SENSING S56C), Argus sensor 0 = left, 1 = right\",\n"
                "  \"width\": %u,\n  \"height\": %u,\n  \"binning\": %d,\n  \"every\": %d,\n"
                "  \"sensor_width\": %u,\n  \"sensor_height\": %u,\n"
                "  \"pixels\": \"grey (Y plane), %d x %d pixels averaged into one\",\n"
                "  \"t_ns\": \"left eye start of frame, Thor hardware clock (Argus SensorTimestampTsc), ns\"\n}\n",
                out_w, out_h, options.binning, options.every, size.width(), size.height(),
                options.binning, options.binning);
        fclose(meta);
    }

    UniqueObj<Request> request(iSession->createRequest());
    IRequest* iRequest = interface_cast<IRequest>(request);
    iRequest->enableOutputStream(streams[0].get());
    iRequest->enableOutputStream(streams[1].get());
    if (iSession->repeat(request.get()) != STATUS_OK) { fprintf(stderr, "can't start capturing\n"); return 1; }

    printf("recording %u x %u grey pairs, every %d (of 30/s), into %s; Ctrl-C to stop\n",
           out_w, out_h, options.every, options.folder.c_str());
    DiskWriter writer(options.folder, out_w, out_h);
    uint64_t matched = 0, queued = 0, dropped = 0, unpaired = 0, unreadable = 0;
    double largest_gap_us = 0;
    Shot left, right;
    const auto started = std::chrono::steady_clock::now();
    const auto end = started + std::chrono::seconds(options.seconds);
    bool ok = take(iConsumers[0], "left", &left) && take(iConsumers[1], "right", &right);
    while (ok && !g_stop && std::chrono::steady_clock::now() < end) {
        if (left.number != right.number) {      // one eye is a picture behind: drop its older one
            ++unpaired;
            if (left.number < right.number) { release(&left); ok = take(iConsumers[0], "left", &left); }
            else { release(&right); ok = take(iConsumers[1], "right", &right); }
            continue;
        }
        if (matched++ % options.every == 0) {
            Pair pair;
            pair.index = queued;
            pair.t_ns = left.sof_ns;
            pair.left_number = left.number;
            pair.right_number = right.number;
            pair.gap_us = (left.sof_ns > left.sof2_ns ? left.sof_ns - left.sof2_ns : left.sof2_ns - left.sof_ns) / 1000.0;
            largest_gap_us = std::max(largest_gap_us, pair.gap_us);
            if (!grey_plane(left.frame, options.binning, size.width(), size.height(), &pair.left) ||
                !grey_plane(right.frame, options.binning, size.width(), size.height(), &pair.right)) {
                ++unreadable;
            } else if (writer.push(std::move(pair))) {
                if (++queued % 50 == 0) {
                    const double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
                    printf("\r%llu pairs saved in %.0f s, %llu dropped (disk behind)   ",
                           static_cast<unsigned long long>(queued), s, static_cast<unsigned long long>(dropped));
                    fflush(stdout);
                }
            } else {
                ++dropped;
            }
        }
        release(&left);
        release(&right);
        ok = take(iConsumers[0], "left", &left) && take(iConsumers[1], "right", &right);
    }
    release(&left);
    release(&right);
    iSession->stopRepeat();
    iSession->waitForIdle();
    const uint64_t written = writer.finish();
    const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();

    printf("\n%llu pairs written in %.1f s (%.1f/s) to %s\n", static_cast<unsigned long long>(written), seconds,
           written / seconds, options.folder.c_str());
    printf("dropped because the disk was behind: %llu; unpaired pictures: %llu; pixels unreadable: %llu; "
           "largest gap between the eyes: %.1f us\n", static_cast<unsigned long long>(dropped),
           static_cast<unsigned long long>(unpaired), static_cast<unsigned long long>(unreadable), largest_gap_us);
    if (unreadable) printf("pixels unreadable: Argus wouldn't map the picture's memory (tell Claude)\n");
    return writer.failed() || written == 0 ? 1 : 0;
}
