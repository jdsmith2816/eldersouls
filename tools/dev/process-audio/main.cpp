#include <windows.h>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <mmdeviceapi.h>
#include <wrl.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

using Microsoft::WRL::ComPtr;

void check(HRESULT hr, const char* operation)
{
    if (FAILED(hr)) {
        std::cerr << operation << ": HRESULT 0x" << std::hex << hr << '\n';
        throw std::runtime_error(operation);
    }
}

struct Handle {
    HANDLE value;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

HANDLE createEvent()
{
    HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!event) throw std::runtime_error("CreateEventW failed");
    return event;
}

class Activation final : public Microsoft::WRL::RuntimeClass<
    Microsoft::WRL::RuntimeClassFlags<Microsoft::WRL::ClassicCom>,
    IActivateAudioInterfaceCompletionHandler, Microsoft::WRL::FtmBase> {
public:
    Handle completed{createEvent()};
    HRESULT result = E_PENDING;
    ComPtr<IAudioClient> client;

    STDMETHOD(ActivateCompleted)(IActivateAudioInterfaceAsyncOperation* operation) override
    {
        ComPtr<IUnknown> unknown;
        HRESULT activated = E_FAIL;
        result = operation->GetActivateResult(&activated, &unknown);
        if (SUCCEEDED(result)) result = activated;
        if (SUCCEEDED(result)) result = unknown.As(&client);
        SetEvent(completed.value);
        return S_OK;
    }
};

class Wave {
    std::ofstream file;
    uint32_t bytes = 0;
public:
    explicit Wave(const std::filesystem::path& path) : file(path, std::ios::binary | std::ios::trunc)
    {
        file.exceptions(std::ios::badbit | std::ios::failbit);
        const std::array<unsigned char, 44> header{
            'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',
            16,0,0,0,1,0,2,0,0x80,0xbb,0,0,0,0xee,2,0,4,0,16,0,
            'd','a','t','a',0,0,0,0};
        file.write(reinterpret_cast<const char*>(header.data()), header.size());
    }

    void write(const BYTE* data, uint32_t frames)
    {
        const uint64_t size = uint64_t(frames) * 4;
        if (size + bytes > UINT32_MAX - 36) throw std::runtime_error("WAV exceeds RIFF size limit");
        if (data) file.write(reinterpret_cast<const char*>(data), size);
        else {
            const std::array<char, 8192> silence{};
            for (uint64_t remaining = size; remaining;) {
                const auto chunk = std::min<uint64_t>(remaining, silence.size());
                file.write(silence.data(), chunk);
                remaining -= chunk;
            }
        }
        bytes += static_cast<uint32_t>(size);
    }

    void finish()
    {
        const uint32_t riff = bytes + 36;
        file.seekp(4);
        file.write(reinterpret_cast<const char*>(&riff), 4);
        file.seekp(40);
        file.write(reinterpret_cast<const char*>(&bytes), 4);
        file.close();
    }
};

int wmain(int argc, wchar_t** argv)
{
    try {
        if (argc != 3) throw std::runtime_error("usage: process-audio PID OUTPUT.wav; close stdin to stop");
        const auto pid = std::stoul(argv[1]);
        if (!pid) throw std::runtime_error("PID must be nonzero");
        Handle process{OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid)};
        if (!process.value) throw std::runtime_error("Cannot open target process");
        check(CoInitializeEx(nullptr, COINIT_MULTITHREADED), "CoInitializeEx");
        auto activation = Microsoft::WRL::Make<Activation>();
        AUDIOCLIENT_ACTIVATION_PARAMS parameters{};
        parameters.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
        parameters.ProcessLoopbackParams.TargetProcessId = pid;
        parameters.ProcessLoopbackParams.ProcessLoopbackMode = PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
        PROPVARIANT variant{};
        variant.vt = VT_BLOB;
        variant.blob.cbSize = sizeof(parameters);
        variant.blob.pBlobData = reinterpret_cast<BYTE*>(&parameters);
        ComPtr<IActivateAudioInterfaceAsyncOperation> operation;
        check(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,
            __uuidof(IAudioClient), &variant, activation.Get(), &operation), "ActivateAudioInterfaceAsync");
        if (WaitForSingleObject(activation->completed.value, 15000) != WAIT_OBJECT_0)
            throw std::runtime_error("Audio activation timed out");
        check(activation->result, "Process loopback activation");
        WAVEFORMATEX format{WAVE_FORMAT_PCM, 2, 48000, 192000, 4, 16, 0};
        check(activation->client->Initialize(AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
            0, 0, &format, nullptr), "IAudioClient::Initialize");
        Handle samples{createEvent()};
        check(activation->client->SetEventHandle(samples.value), "SetEventHandle");
        ComPtr<IAudioCaptureClient> capture;
        check(activation->client->GetService(IID_PPV_ARGS(&capture)), "GetService");
        Wave wave(argv[2]);
        LARGE_INTEGER clock{}, frequency{};
        QueryPerformanceFrequency(&frequency);
        QueryPerformanceCounter(&clock);
        const double started = double(clock.QuadPart) / frequency.QuadPart;
        check(activation->client->Start(), "IAudioClient::Start");
        std::cout << std::setprecision(17) << "{\"startedQpcSeconds\":" << started
                  << ",\"pid\":" << pid << ",\"sampleRate\":48000,\"channels\":2}" << std::endl;
        bool first = true;
        uint64_t framesWritten = 0;
        uint32_t discontinuities = 0;
        for (;;) {
            DWORD available = 0;
            if (!PeekNamedPipe(GetStdHandle(STD_INPUT_HANDLE), nullptr, 0, nullptr, &available, nullptr)) {
                if (GetLastError() == ERROR_BROKEN_PIPE) break;
                throw std::runtime_error("stdin must be a pipe");
            }
            if (available) break;
            if (WaitForSingleObject(process.value, 0) == WAIT_OBJECT_0)
                throw std::runtime_error("Target process exited during capture");
            WaitForSingleObject(samples.value, 50);
            UINT32 frames = 0;
            check(capture->GetNextPacketSize(&frames), "GetNextPacketSize");
            while (frames) {
                BYTE* data = nullptr;
                DWORD flags = 0;
                UINT64 position = 0, timestamp = 0;
                check(capture->GetBuffer(&data, &frames, &flags, &position, &timestamp), "GetBuffer");
                if (flags & AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR)
                    throw std::runtime_error("Audio packet timestamp is invalid");
                if (flags & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) ++discontinuities;
                const double packetTime = double(timestamp) / 10000000.0;
                const int64_t offset = static_cast<int64_t>((packetTime - started) * 48000.0 + 0.5);
                if (first) {
                    if (offset < -4800 || offset > 48000 * 10)
                        throw std::runtime_error("Audio timestamp does not match the QPC clock");
                    if (offset > 0) {
                        wave.write(nullptr, static_cast<uint32_t>(offset));
                        framesWritten += offset;
                    }
                    first = false;
                }
                // Packet timestamps preserve gaps if the target stops submitting audio.
                if (offset > static_cast<int64_t>(framesWritten) + 48) {
                    const auto gap = offset - framesWritten;
                    if (gap > 48000 * 10) throw std::runtime_error("Audio packet gap exceeds ten seconds");
                    wave.write(nullptr, static_cast<uint32_t>(gap));
                    framesWritten += gap;
                }
                const auto skip = offset < 0 ? static_cast<UINT32>(std::min<int64_t>(frames, -offset)) : 0;
                wave.write((flags & AUDCLNT_BUFFERFLAGS_SILENT) ? nullptr : data + skip * 4, frames - skip);
                framesWritten += frames - skip;
                check(capture->ReleaseBuffer(frames), "ReleaseBuffer");
                check(capture->GetNextPacketSize(&frames), "GetNextPacketSize");
            }
        }
        check(activation->client->Stop(), "IAudioClient::Stop");
        wave.finish();
        std::cout << "{\"frames\":" << framesWritten << ",\"discontinuities\":" << discontinuities << "}" << std::endl;
        return framesWritten ? 0 : 2;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
