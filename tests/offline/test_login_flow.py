"""所有场景都从首页开始，经过与真实用例相同的 Page 和 Flow。"""

import pytest

from flows.baidu_login import BaiduLoginFlow


@pytest.mark.parametrize(
    "layout,agreement,expected",
    [
        ("dialog", "unchecked", "checked"),
        ("dialog", "checked", "checked"),
        ("dialog", "label", "checked"),
        ("iframe", "unchecked", "checked"),
        ("redirect", "absent", "absent"),
        ("redirect", "hidden", "absent"),
    ],
)
def test_rejection_and_agreement(page, baidu_stub, layout, agreement, expected):
    submissions = baidu_stub(layout, agreement)
    result = BaiduLoginFlow(page).run(timeout_ms=2500)

    assert result.status == "rejected", result.message
    assert "账号或密码错误" in result.message
    assert result.agreement == expected
    assert submissions == [
        {
            "synthetic": True,
            "longEnough": True,
            "agreed": expected == "checked",
            "remembered": False,
        }
    ]


@pytest.mark.parametrize(
    "outcome,expected",
    [("success", "success"), ("challenge", "challenge"), ("disappear", "timeout")],
)
def test_login_needs_positive_evidence(page, baidu_stub, outcome, expected):
    submissions = baidu_stub(outcome=outcome)
    result = BaiduLoginFlow(page).run(timeout_ms=500 if outcome == "disappear" else 2500)

    assert result.status == expected, result.message
    assert len(submissions) == 1


def test_failure_is_not_confused_with_a_network_error(page):
    page.context.route("**/*", lambda route: route.fulfill(status=503, body="unavailable"))
    result = BaiduLoginFlow(page).run()
    assert result.status == "page_error"
    assert "503" in result.message


def test_stop_before_typing_on_challenge(page, baidu_stub):
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('form').insertAdjacentHTML(
          'afterbegin', '<input name="verifyCode" placeholder="验证码">');
      });
    """)
    result = BaiduLoginFlow(page).run()
    assert result.status == "challenge"
    assert page.locator('[name="userName"]').input_value() == ""
    assert not submissions


def test_success_after_frame_removed(page, baidu_stub):
    submissions = baidu_stub(layout="iframe", outcome="disappear")
    page.add_init_script("""
      if (window === window.top) {
        window.addEventListener('message', event => {
          if (event.data !== 'signed-in') return;
          document.querySelector('#panel').remove();
          document.querySelector('#u1').innerHTML = '<div id="s-top-username">测试用户</div>';
        });
      } else {
        document.addEventListener('submit', () => {
          setTimeout(() => window.parent.postMessage('signed-in', '*'), 80);
        });
      }
    """)
    result = BaiduLoginFlow(page).run(timeout_ms=2500)
    assert result.succeeded, result.message
    assert len(submissions) == 1


def test_no_submission_when_consent_is_disabled(page, baidu_stub):
    submissions = baidu_stub(agreement="disabled")
    result = BaiduLoginFlow(page).run()
    assert result.status == "page_error"
    assert "协议未勾选" in result.message
    assert not submissions


def test_challenge_preserves_redacted_error_text(page, baidu_stub):
    submissions = baidu_stub(outcome="errorWithChallenge")
    result = BaiduLoginFlow(page).run(timeout_ms=2500)
    assert result.status == "challenge"
    assert "账号 [测试账号] 需验证" in result.message
    assert "@example.invalid" not in result.message
    assert len(submissions) == 1
