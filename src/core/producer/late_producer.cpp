/*
 * Copyright (c) 2026 PlayOutVue contributors
 *
 * This file is part of CasparCG (www.casparcg.com).
 *
 * CasparCG is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * CasparCG is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with CasparCG. If not, see <http://www.gnu.org/licenses/>.
 */

#include "../StdAfx.h"

#include "late_producer.h"

#include "../frame/draw_frame.h"
#include "../monitor/monitor.h"

#include <common/env.h>
#include <common/except.h>
#include <common/log.h>

#include <boost/property_tree/ptree.hpp>

#include <algorithm>
#include <future>
#include <limits>
#include <mutex>
#include <thread>
#include <vector>

namespace caspar { namespace core {

namespace {

// Shared with the worker thread, which may outlive the producer by the time it takes to open the file.
struct late_state
{
    std::mutex                      mutex;
    spl::shared_ptr<frame_producer> producer = frame_producer::empty();
    bool                            opened   = false; // producer is the real one
    bool                            failed   = false;
    bool                            closed   = false; // nobody waits for it any more
    std::vector<std::vector<std::wstring>> calls;     // CALL before the file was open: run when it is
};

class late_producer final : public frame_producer
{
    const std::wstring                name_;
    const std::wstring                path_;
    late_factory_t                    factory_;
    bool                              started_ = false; // stage thread
    const std::shared_ptr<late_state> state_   = std::make_shared<late_state>();

    // The real producer, or the empty one until it is open.
    spl::shared_ptr<frame_producer> get() const
    {
        std::lock_guard<std::mutex> lock(state_->mutex);
        return state_->producer;
    }

  public:
    late_producer(std::wstring name, std::wstring path, late_factory_t factory)
        : name_(std::move(name))
        , path_(std::move(path))
        , factory_(std::move(factory))
    {
    }

    ~late_producer()
    {
        std::lock_guard<std::mutex> lock(state_->mutex);
        state_->closed = true;
    }

    void open() override
    {
        if (started_)
            return;
        started_ = true;

        // This runs in the tick, for an item that only waits: whatever goes wrong here stays with that item.
        try {
            open_on_worker();
        } catch (...) {
            {
                std::lock_guard<std::mutex> lock(state_->mutex);
                state_->failed = true;
            }
            // No stack trace: that takes too long for a tick.
            CASPAR_LOG(error) << L"[queue] " << path_ << L" could not be opened: no thread for it.";
        }
    }

    void open_on_worker()
    {
        std::thread([state = state_, factory = std::move(factory_), path = path_] {
            auto producer = frame_producer::empty();
            try {
                producer = factory();
            } catch (...) {
                CASPAR_LOG_CURRENT_EXCEPTION();
            }
            if (producer == frame_producer::empty()) {
                CASPAR_LOG(warning) << L"[queue] " << path << L" could not be opened at its turn.";
            }

            // The calls run without the lock: the stage thread asks is_open() on every tick.
            std::unique_lock<std::mutex> lock(state->mutex);
            while (!state->closed && !state->calls.empty()) {
                const auto calls = std::move(state->calls);
                state->calls.clear();
                lock.unlock();
                for (const auto& params : calls) {
                    try {
                        producer->call(params);
                    } catch (...) {
                        CASPAR_LOG_CURRENT_EXCEPTION();
                    }
                }
                lock.lock();
            }
            if (state->closed)
                return;
            state->failed   = producer == frame_producer::empty();
            state->opened   = !state->failed;
            state->producer = std::move(producer);
        }).detach();
    }

    bool is_open() const override
    {
        std::lock_guard<std::mutex> lock(state_->mutex);
        return state_->opened;
    }

    bool is_ready() override
    {
        // The empty producer says it is ready.
        return is_open() && get()->is_ready();
    }

    bool has_failed() const override
    {
        {
            std::lock_guard<std::mutex> lock(state_->mutex);
            if (state_->failed)
                return true;
        }
        return get()->has_failed();
    }

    draw_frame receive_impl(const video_field field, int nb_samples) override
    {
        return is_open() ? get()->receive(field, nb_samples) : draw_frame{};
    }
    draw_frame last_frame(const video_field field) override
    {
        return is_open() ? get()->last_frame(field) : draw_frame{};
    }
    draw_frame first_frame(const video_field field) override
    {
        return is_open() ? get()->first_frame(field) : draw_frame{};
    }
    std::uint32_t frame_number() const override { return is_open() ? get()->frame_number() : 0; }
    std::uint32_t nb_frames() const override
    {
        return is_open() ? get()->nb_frames() : std::numeric_limits<std::uint32_t>::max();
    }
    std::future<std::wstring> call(const std::vector<std::wstring>& params) override
    {
        {
            std::lock_guard<std::mutex> lock(state_->mutex);
            if (!state_->opened) {
                // No throw: AMCP would send no reply at all.
                if (!state_->failed) {
                    state_->calls.push_back(params);
                }
                std::promise<std::wstring> reply;
                reply.set_value(L"");
                return reply.get_future();
            }
        }
        return get()->call(params);
    }
    monitor::state state() const override { return is_open() ? get()->state() : monitor::state{}; }
    std::wstring   print() const override { return is_open() ? get()->print() : name_ + L"[" + path_ + L"|not open]"; }
    std::wstring   name() const override { return name_; }
};

} // namespace

spl::shared_ptr<frame_producer> create_late_producer(std::wstring name, std::wstring path, late_factory_t factory)
{
    return spl::make_shared<late_producer>(std::move(name), std::move(path), std::move(factory));
}

int queue_open_limit()
{
    static const int limit = std::max(0, env::properties().get(L"configuration.playout.queue-open", 3));
    return limit;
}

}} // namespace caspar::core
