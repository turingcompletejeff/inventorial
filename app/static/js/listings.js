$(function() {
  function errorMessage(xhr) {
    return (xhr.responseJSON && xhr.responseJSON.error) || "Something went wrong. Please try again.";
  }

  // Photos and comparables: confirm, delete, then reload so prices and counts are current
  $(".js-delete").on("click", function() {
    const $button = $(this);
    if (!confirm($button.data("confirm"))) {
      return;
    }
    $button.prop("disabled", true);
    $.post($button.data("url"))
      .done(() => location.reload())
      .fail(xhr => {
        addFlashMessage("danger", errorMessage(xhr));
        $button.prop("disabled", false);
      });
  });

  // An empty query box searches for the listing's title, shown as its placeholder
  function researchQuery() {
    const $query = $("#research-query");
    return $query.val().trim() || $query.attr("placeholder");
  }

  // Pressing Enter in the box searches Craigslist, the first button
  $("#research-form").on("submit", function(e) {
    e.preventDefault();
    const submitter = e.originalEvent && e.originalEvent.submitter;
    const site = $(submitter).data("site") || "craigslist";
    const $button = $(".js-research").prop("disabled", true);
    const $status = $("#research-status").text(site === "ebay"
      ? "Searching eBay..." : "Searching Craigslist. This can take a minute...");
    $.post($(this).data("url"), {query: $("#research-query").val().trim(), site: site})
      .done(data => {
        if (data.added) {
          location.reload();
        } else {
          $status.text("No new comparables found.");
          $button.prop("disabled", false);
        }
      })
      .fail(xhr => {
        $status.text(errorMessage(xhr));
        $button.prop("disabled", false);
      });
  });

  // Facebook doesn't allow searching it from the app, so open its own search in a new tab
  $("#search-facebook").on("click", function() {
    window.open($(this).data("url") + encodeURIComponent(researchQuery()), "_blank", "noopener");
  });

  // Sites an item is listed on: pick the site first, then its link can be filled in
  function syncSiteRow(row) {
    const $row = $(row);
    $row.find("input").prop("disabled", !$row.find("select").val());
  }

  const $siteRows = $("#site-rows");
  const maxSites = 20;  // MAX_LINKS in forms/listing.py
  let nextSite = $siteRows.children().length;

  function syncSites() {
    $siteRows.children().each((i, row) => syncSiteRow(row));
    $("#add-site").prop("disabled", $siteRows.children().length >= maxSites);
  }

  $("#add-site").on("click", function() {
    const html = $("#site-row-template").html().replaceAll("__index__", nextSite++);
    $(html).appendTo($siteRows).find("select").trigger("focus");
    syncSites();
  });

  $siteRows.on("change", "select", function() {
    const $row = $(this).closest(".site-row");
    syncSiteRow($row);
    $row.find("input").trigger("focus");
  });

  $siteRows.on("click", ".js-remove-site", function() {
    $(this).closest(".site-row").remove();
    syncSites();
  });

  syncSites();

  $("#images").on("change", function() {
    const $preview = $("#image-preview").empty();
    Array.from(this.files).forEach(file => {
      $("<img>", { src: URL.createObjectURL(file), alt: file.name }).appendTo($preview);
    });
  });
});
