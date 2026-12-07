
"""Boundary tests for Smart Bookstore business rules."""

from dataclasses import asdict
from typing import ClassVar

import pytest

from core import config
from core import models as m
from core.account_rules import (
    NO_ORDER,
    TO_ORDER,
    check_promotion,
    classify_book,
    compute_cost,
    count_in,
    filter_text,
    moderate,
    reopen_account,
    update_lists,
)
from core.store import Store

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


@pytest.fixture
def book(store):
    return store.save_book({
        "title": "Test Book",
        "author": "Test Author",
        "category": "Literature",
        "price": 20.00,
    })


def make_ratings(stars, purchaser_indices=()):
    purchaser_indices = set(purchaser_indices)

    return [
        m.Rating(
            user_id=f"user{i}",
            book_id="book1",
            stars=star,
            is_purchaser=i in purchaser_indices,
        )
        for i, star in enumerate(stars)
    ]


def blocked_comment(user_id, book_id="book1"):
    return m.Comment(
        user_id=user_id,
        book_id=book_id,
        text="crap crap crap crap",
    )


# ---------------------------------------------------------------------------
# compute_cost()
# ---------------------------------------------------------------------------


class TestComputeCost:

    def test_regular_customer_normal_purchase(self):
        customer = m.RegisteredCustomer("rc1", "Alice", balance=100)

        assert compute_cost(50, customer) == (0, 0.0)

    def test_exact_balance_no_fine(self):
        customer = m.RegisteredCustomer("rc1", "Alice", balance=20)

        assert compute_cost(20, customer) == (0, 0.0)

    def test_cost_one_cent_above_balance(self):
        customer = m.RegisteredCustomer("rc1", "Alice", balance=19.99)

        assert compute_cost(20, customer) == (0, config.FINE)

    def test_zero_balance(self):
        customer = m.RegisteredCustomer("rc1", "Alice", balance=0)

        assert compute_cost(10, customer) == (0, config.FINE)

    def test_empty_cart(self):
        customer = m.RegisteredCustomer("rc1", "Alice", balance=100)

        assert compute_cost(0, customer) == (0, 0.0)

    def test_vip_discount(self):
        customer = m.VIPCustomer("vc1", "Bob", balance=100)

        discount, fine = compute_cost(100, customer)

        assert discount == 10
        assert fine == 0.0

    def test_vip_fine_applied_after_discount(self):
        customer = m.VIPCustomer("vc1", "Bob", balance=89)

        discount, fine = compute_cost(100, customer)

        assert discount == 10
        assert fine == config.FINE

    def test_vip_exact_discounted_balance_no_fine(self):
        customer = m.VIPCustomer("vc1", "Bob", balance=90)

        assert compute_cost(100, customer) == (10, 0.0)

# ---------------------------------------------------------------------------
# check_promotion()
# ---------------------------------------------------------------------------

class TestCheckPromotion:

    def test_exactly_three_purchases_not_promoted(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice", purchase_count=3
        )

        check_promotion(customer)

        assert isinstance(customer, m.RegisteredCustomer)
        assert not isinstance(customer, m.VIPCustomer)

    def test_four_purchases_returns_new_vip_and_preserves_original(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice", balance=125.50, warnings=1, purchase_count=4, amount_paid=80
        )
        original = asdict(customer)

        promoted = check_promotion(customer)

        assert promoted is not customer
        assert type(customer) is m.RegisteredCustomer
        assert customer.role == m.RC
        assert asdict(customer) == original
        assert type(promoted) is m.VIPCustomer
        assert promoted.role == m.VC
        assert asdict(promoted) == original

    def test_exactly_200_dollars_not_promoted(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice", amount_paid=200
        )

        check_promotion(customer)

        assert not isinstance(customer, m.VIPCustomer)

    def test_more_than_200_dollars_promotes(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice", amount_paid=200.01
        )

        assert isinstance(check_promotion(customer), m.VIPCustomer)

    def test_either_condition_is_enough(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            purchase_count=4,
            amount_paid=0,
        )

        assert isinstance(check_promotion(customer), m.VIPCustomer)

    def test_both_conditions_not_required(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            purchase_count=0,
            amount_paid=201,
        )

        assert isinstance(check_promotion(customer), m.VIPCustomer)

    def test_vip_stays_vip(self):
        customer = m.VIPCustomer(
            "vc1", "Bob",
            purchase_count=0,
            amount_paid=0,
        )

        assert isinstance(check_promotion(customer), m.VIPCustomer)


# ---------------------------------------------------------------------------
# reopen_account()
# ---------------------------------------------------------------------------

class TestReopenAccount:

    def test_active_account_cannot_be_reopened(self):
        customer = m.RegisteredCustomer("rc1", "Alice")

        with pytest.raises(ValueError, match="already active"):
            reopen_account(customer)

    def test_balance_suspension_with_zero_balance(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            balance=0,
            status=m.SUSPENDED,
            suspend_reason=m.BALANCE,
        )

        with pytest.raises(ValueError, match=r"above \$0"):
            reopen_account(customer)

    def test_balance_suspension_with_negative_balance(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            balance=-10,
            status=m.SUSPENDED,
            suspend_reason=m.BALANCE,
        )

        with pytest.raises(ValueError, match=r"above \$0"):
            reopen_account(customer)

    def test_balance_suspension_with_positive_balance(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            balance=50,
            status=m.SUSPENDED,
            suspend_reason=m.BALANCE,
        )

        reopened = reopen_account(customer)

        assert reopened.status == m.ACTIVE
        assert reopened.suspend_reason is None
        assert reopened.balance == 50

    def test_warning_suspension_reopens_and_resets_warnings(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            warnings=3,
            status=m.SUSPENDED,
            suspend_reason=m.WARNINGS,
        )

        reopened = reopen_account(customer)

        assert reopened.status == m.ACTIVE
        assert reopened.suspend_reason is None
        assert reopened.warnings == 0

    def test_unknown_suspension_reason(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            status=m.SUSPENDED,
            suspend_reason="unknown",
        )

        with pytest.raises(ValueError, match="unknown suspension reason"):
            reopen_account(customer)

    def test_reopening_does_not_modify_original_customer(self):
        customer = m.RegisteredCustomer(
            "rc1", "Alice",
            balance=50,
            status=m.SUSPENDED,
            suspend_reason=m.BALANCE,
        )

        reopened = reopen_account(customer)

        assert reopened is not customer
        assert customer.status == m.SUSPENDED
        assert reopened.status == m.ACTIVE

# ---------------------------------------------------------------------------
# classify_book()
# ---------------------------------------------------------------------------

class TestClassifyBook:

    def test_no_ratings(self):
        assert classify_book([]) is None

    def test_exactly_three_ratings(self):
        ratings = make_ratings([1, 1, 1])

        assert classify_book(ratings) is None

    def test_four_low_ratings_no_order(self):
        ratings = make_ratings([1, 1, 1, 1])

        assert classify_book(ratings) == NO_ORDER

    def test_four_high_ratings_to_order(self):
        ratings = make_ratings([5, 5, 5, 5])

        assert classify_book(ratings) == TO_ORDER

    def test_average_exactly_two_neither_list(self):
        ratings = make_ratings([1, 1, 3, 3])

        assert classify_book(ratings) is None

    def test_average_exactly_four_neither_list(self):
        ratings = make_ratings([3, 5, 3, 5])

        assert classify_book(ratings) is None

    def test_average_between_two_and_four_neither_list(self):
        ratings = make_ratings([2, 3, 3, 4])

        assert classify_book(ratings) is None

    def test_purchaser_rating_has_extra_weight(self):
        # Without purchaser weighting, the average is exactly 2.
        # With purchaser weighting, the average becomes 1.8.
        ratings = make_ratings(
            [1, 1, 1, 5],
            purchaser_indices={0},
        )

        assert classify_book(ratings) == NO_ORDER

    def test_purchaser_weight_uses_config_constant(self):
        ratings = make_ratings(
            [1, 5, 5, 5],
            purchaser_indices={0},
        )

        expected = (
            config.PURCHASER_WEIGHT * 1 + 5 + 5 + 5
        ) / (
            config.PURCHASER_WEIGHT + 3
        )

        result = classify_book(ratings)

        if expected < config.NO_ORDER_BELOW:
            assert result == NO_ORDER
        elif expected > config.TO_ORDER_ABOVE:
            assert result == TO_ORDER
        else:
            assert result is None


# ---------------------------------------------------------------------------
# update_lists()
# ---------------------------------------------------------------------------

class TestUpdateLists:

    def test_low_rated_book_added_to_no_order(self, store, book):
        for i in range(4):
            store.save_rating(
                m.Rating(None, book.book_id, 1),
                1,
            )

        lists = update_lists(book, store)

        assert book.book_id in lists.no_order
        assert book.book_id not in lists.to_order

    def test_high_rated_book_added_to_to_order(self, store, book):
        for i in range(4):
            store.save_rating(
                m.Rating(None, book.book_id, 5),
                1,
            )

        lists = update_lists(book, store)

        assert book.book_id in lists.to_order
        assert book.book_id not in lists.no_order

    def test_book_removed_when_no_longer_qualifying(self, store, book):
        lists = m.BookLists(no_order=[book.book_id])
        store.save_lists(lists)

        update_lists(book, store)

        updated = store.load("lists")

        assert book.book_id not in updated.no_order
        assert book.book_id not in updated.to_order

    def test_book_never_appears_on_both_lists(self, store, book):
        store.save_lists(
            m.BookLists(
                no_order=[book.book_id],
                to_order=[book.book_id],
            )
        )

        for i in range(4):
            store.save_rating(
                m.Rating(None, book.book_id, 5),
                1,
            )

        lists = update_lists(book, store)

        assert book.book_id not in lists.no_order
        assert book.book_id in lists.to_order


# ---------------------------------------------------------------------------
# count_in() and filter_text()
# ---------------------------------------------------------------------------

class TestTabooRules:

    taboo: ClassVar[set[str]] = {
        "crap", "damn", "idiot", "moron", "stupid", "trash"
    }

    def test_no_taboo_words(self):
        assert count_in("This is a nice book", self.taboo) == 0

    def test_one_taboo_word(self):
        assert count_in("This is crap", self.taboo) == 1

    def test_case_insensitive(self):
        assert count_in("CRAP Crap crap", self.taboo) == 3

    def test_punctuation_does_not_prevent_match(self):
        assert count_in("crap, damn! idiot.", self.taboo) == 3

    def test_substring_is_not_a_match(self):
        assert count_in("crappiness", self.taboo) == 0

    def test_exactly_three_taboo_words_are_allowed(self):
        text = "crap damn stupid"

        filtered, blocked = filter_text(text, self.taboo)

        assert blocked is False
        assert filtered == "**** **** ******"

    def test_four_taboo_words_are_blocked(self):
        text = "crap crap crap crap"

        filtered, blocked = filter_text(text, self.taboo)

        assert blocked is True
        assert filtered == text

    def test_masking_preserves_normal_words(self):
        filtered, blocked = filter_text(
            "This damn book is crap",
            self.taboo,
        )

        assert blocked is False
        assert filtered == "This **** book is ****"

    def test_repeated_taboo_words_are_counted(self):
        assert count_in("crap crap crap crap", self.taboo) == 4


# ---------------------------------------------------------------------------
# moderate()
# ---------------------------------------------------------------------------

class TestModeration:

    @pytest.fixture(autouse=True)
    def setup(self, store, book):
        self.store = store
        self.book = book
        self.store.save_taboo(
            m.TabooList({
                "crap", "damn", "idiot",
                "moron", "stupid", "trash"
            })
        )

    def test_clean_comment_is_saved(self):
        comment = m.Comment(
            None, self.book.book_id, "Excellent book"
        )

        result = moderate(comment, self.store)

        assert result == m.SHOWN
        assert comment.status == m.SHOWN
        assert len(self.store.load_comments(self.book.book_id)) == 1

    def test_taboo_words_are_masked(self):
        comment = m.Comment(
            None, self.book.book_id, "This is trash and stupid"
        )

        result = moderate(comment, self.store)

        assert result == m.SHOWN
        assert comment.text == "This is ***** and ******"

    def test_three_taboo_words_do_not_block(self):
        comment = m.Comment(
            None, self.book.book_id, "idiot moron trash"
        )

        result = moderate(comment, self.store)

        assert result == m.SHOWN
        assert comment.text == "***** ***** *****"

    def test_four_taboo_words_block_visitor_comment(self):
        comment = blocked_comment(None, self.book.book_id)

        result = moderate(comment, self.store)

        assert result == m.BLOCKED
        assert self.store.load_comments(self.book.book_id) == []

    def test_blocked_registered_customer_gets_warning(self):
        self.store.create_user("rc1", "Alice")

        comment = blocked_comment("rc1", self.book.book_id)

        moderate(comment, self.store)

        updated = self.store.get_user("rc1")

        assert updated.warnings == 1
        assert updated.status == m.ACTIVE

    def test_exactly_two_warnings_does_not_suspend(self):
        customer = self.store.create_user("rc1", "Alice")
        customer.warnings = 1
        self.store.save_user(customer)

        moderate(
            blocked_comment("rc1", self.book.book_id),
            self.store,
        )

        updated = self.store.get_user("rc1")

        assert updated.warnings == 2
        assert updated.status == m.ACTIVE

    def test_third_warning_suspends_rc(self):
        customer = self.store.create_user("rc1", "Alice")
        customer.warnings = 2
        self.store.save_user(customer)

        moderate(
            blocked_comment("rc1", self.book.book_id),
            self.store,
        )

        updated = self.store.get_user("rc1")

        assert updated.warnings == 3
        assert updated.status == m.SUSPENDED
        assert updated.suspend_reason == m.WARNINGS

    def test_third_warning_demotes_vip(self):
        customer = self.store.create_user(
            "vc1", "Bob", role=m.VC
        )
        customer.warnings = 2
        customer.purchase_count = 5
        customer.amount_paid = 300
        self.store.save_user(customer)

        moderate(
            blocked_comment("vc1", self.book.book_id),
            self.store,
        )

        updated = self.store.get_user("vc1")

        assert isinstance(updated, m.RegisteredCustomer)
        assert not isinstance(updated, m.VIPCustomer)
        assert updated.role == m.RC
        assert updated.warnings == 0
        assert updated.purchase_count == 0
        assert updated.amount_paid == 0

    def test_blocked_comment_is_not_visible(self):
        comment = blocked_comment("rc1", self.book.book_id)
        self.store.create_user("rc1", "Alice")

        moderate(comment, self.store)

        assert self.store.load_comments(self.book.book_id) == []
