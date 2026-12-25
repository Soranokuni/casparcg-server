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

#include "../../StdAfx.h"

#include "fault_producer.h"

#include "../../frame/draw_frame.h"
#include "../../monitor/monitor.h"
#include "../frame_producer_registry.h"

#include <common/except.h>

#include <boost/algorithm/string/predicate.hpp>
#include <boost/lexical_cast.hpp>

namespace caspar { namespace core {

namespace {

class fault_producer final : public frame_producer
{
    const spl::shared_ptr<frame_producer> producer_;
    const int                             throw_at_;
    int                                   delivered_ = 0;

  public:
    fault_producer(spl::shared_ptr<frame_producer> producer, int throw_at)
        : producer_(std::move(producer))
        , throw_at_(throw_at)
    {
    }

    draw_frame receive_impl(const video_field field, int nb_samples) override
    {
        if (delivered_ >= throw_at_) {
            CASPAR_THROW_EXCEPTION(invalid_operation() << msg_info("Fault injected on purpose."));
        }
        auto frame = producer_->receive(field, nb_samples);
        if (frame) {
            delivered_ += 1;
        }
        return frame;
    }

    draw_frame last_frame(const video_field field) override { return producer_->last_frame(field); }
    draw_frame first_frame(const video_field field) override { return producer_->first_frame(field); }
    std::future<std::wstring> call(const std::vector<std::wstring>& params) override { return producer_->call(params); }
    monitor::state            state() const override { return producer_->state(); }
    std::wstring              print() const override { return L"fault[" + producer_->print() + L"]"; }
    std::wstring              name() const override { return L"fault"; }
    std::uint32_t             frame_number() const override { return producer_->frame_number(); }
    std::uint32_t             nb_frames() const override { return producer_->nb_frames(); }
    bool                      is_ready() override { return producer_->is_ready(); }
    bool                      has_failed() const override { return producer_->has_failed(); }
    void                      open() override { producer_->open(); }
    bool                      is_open() const override { return producer_->is_open(); }
};

} // namespace

spl::shared_ptr<frame_producer> create_fault_producer(const frame_producer_dependencies& dependencies,
                                                      const std::vector<std::wstring>&   params)
{
    if (params.size() < 4 || !boost::iequals(params.at(0), L"[FAULT]") || !boost::iequals(params.at(1), L"THROW")) {
        return frame_producer::empty();
    }

    const int throw_at = boost::lexical_cast<int>(params.at(2));
    return spl::make_shared<fault_producer>(
        dependencies.producer_registry->create_producer(
            dependencies, std::vector<std::wstring>(params.begin() + 3, params.end())),
        throw_at);
}

}} // namespace caspar::core
